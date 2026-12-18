namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    internal static class OrchestratorConstants
    {
        public const int LLM_MAX_RETRIES = 3;
        public const int MCP_MAX_RETRIES = 3;
        public const int RETRY_DELAY_MS = 1000;
        public const string DEFAULT_LLM_MODEL = "gpt-5.2";
        public const double STANDARDIZE_TEMPERATURE = 0.3;
        public const double SCRIPT_GEN_TEMPERATURE = 0.1;
        public const int STANDARDIZE_MAX_TOKENS = 20480;
        public const int SCRIPT_GEN_MAX_TOKENS = 16384;
        public const int HTML_TRUNCATE_LENGTH = 3000;
        public const int OPENAI_TIMEOUT_MINUTES = 5;
        /* MCP_TIMEOUT_MINUTES: 5 分钟（300秒）
         * 登录流程（OTP + 导航）可能耗时 46s+，1 分钟超时会导致登录被中断。
         * Evidence: runGuid=d2d10419 Step2 failed — login OTP completed at 46s but
         *   HttpClient.Timeout of 60s elapsed during homepage navigation.
         * 5 分钟兼顾防御性超时与登录/脚本执行的实际需要。 */
        public const int MCP_TIMEOUT_MINUTES = 5;

        /* P-Fix-GenExecConsistency (2026-09-01): SINGLE SOURCE of the B4 forbidden
         * script patterns. Previously the list lived only in OrchestratorStepExecutor
         * (the execution-side gate), so the LLM script-generation prompts (02/04)
         * never told the model these calls are rejected at runtime — the generator
         * produced scripts that its own execution side blocked.
         *
         * DB evidence (batch run 2026-09-01 05:46): 6/10 failures were
         * "Script blocked by B4 static security check (pattern=os.remove...)" —
         * the largest single failure source. Same class of bug as the earlier
         * helper-injection fingerprint split: generation side unaware of
         * execution-side constraints.
         *
         * This constant is consumed by BOTH sides:
         *   - OrchestratorStepExecutor.IsScriptBlocked (runtime enforcement)
         *   - OrchestratorPromptProvider (appends the list to generation prompts)
         * One list, two consumers — they can never diverge again.
         *
         * Pattern notes (historical fixes, keep):
         *   - "import os" intentionally NOT forbidden (template-injected, harmless
         *     without os.system/popen/exec* calls) — P-Fix-B4-ImportOs.
         *   - " open(" with leading space avoids matching _is_open()/wait_for
         *     helpers — P-Fix-B4-OpenFalsePositive. */
        internal static readonly string[] ForbiddenScriptPatterns = new[]
        {
            "import subprocess",
            "__import__",
            "eval(",
            "exec(",
            " open(",
            "os.system",
            "os.popen",
            "os.exec",
            "os.remove",
            "os.unlink",
            "os.rmdir",
            "subprocess.Popen",
            "subprocess.run"
        };
    }
}