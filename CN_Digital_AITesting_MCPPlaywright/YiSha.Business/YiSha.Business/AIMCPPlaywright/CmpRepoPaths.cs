using System;
using System.IO;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Single source of truth for the CMP (semantic harness / MCP) repo location
    /// and the Python interpreter used to run its scripts.
    ///
    /// CMP root priority:
    ///   1. appsettings Orchestrator:Harness:CmpRepoRoot (absolute, or relative to the backend bin dir)
    ///   2. env ONTOLOGY_REPO_ROOT + "\CN_Digital_AITesting_MCPPlaywrightCMP" (legacy)
    ///   3. walk up from the backend bin dir looking for a sibling CN_Digital_AITesting_MCPPlaywrightCMP
    ///   4. legacy default d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP
    ///
    /// Python priority:
    ///   1. appsettings Orchestrator:Harness:PythonExecutable (a path relative to the CMP root is allowed)
    ///   2. env HARNESS_PYTHON
    ///   3. &lt;CmpRoot&gt;\.venv\Scripts\python.exe when present
    ///   4. "python" from PATH
    /// </summary>
    public static class CmpRepoPaths
    {
        public const string CmpFolderName = "CN_Digital_AITesting_MCPPlaywrightCMP";
        private const string LegacyRepoRoot = @"d:\EDGE\AI\codenew";

        private static readonly Lazy<string> _cmpRoot = new Lazy<string>(ResolveCmpRoot);
        private static readonly Lazy<string> _python = new Lazy<string>(ResolvePythonExecutable);

        /// <summary>CMP repo root, e.g. D:\Pactera\AITesting\CN_Digital_AITesting_MCPPlaywrightCMP.</summary>
        public static string CmpRoot => _cmpRoot.Value;

        /// <summary>Parent directory of the CMP repo (where sibling repos live).</summary>
        public static string RepoRoot => Path.GetDirectoryName(CmpRoot.TrimEnd('\\', '/')) ?? CmpRoot;

        public static string ScriptsDir => Path.Combine(CmpRoot, "scripts");

        public static string PythonExecutable => _python.Value;

        private static string ResolveCmpRoot()
        {
            string resolved;
            string source;

            var cfg = GlobalContext.Configuration?["Orchestrator:Harness:CmpRepoRoot"];
            var envRepoRoot = Environment.GetEnvironmentVariable("ONTOLOGY_REPO_ROOT");
            if (!string.IsNullOrWhiteSpace(cfg))
            {
                resolved = Path.IsPathRooted(cfg)
                    ? Path.GetFullPath(cfg)
                    : Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, cfg));
                source = "appsettings Orchestrator:Harness:CmpRepoRoot";
            }
            else if (!string.IsNullOrWhiteSpace(envRepoRoot))
            {
                resolved = Path.Combine(envRepoRoot, CmpFolderName);
                source = "env ONTOLOGY_REPO_ROOT";
            }
            else if ((resolved = FindSiblingCmpRoot()) != null)
            {
                source = "walk-up from " + AppContext.BaseDirectory;
            }
            else
            {
                resolved = Path.Combine(LegacyRepoRoot, CmpFolderName);
                source = "legacy default";
            }

            if (Directory.Exists(resolved))
            {
                LogHelper.Info($"[CmpRepoPaths] CmpRoot={resolved} (source={source})");
            }
            else
            {
                LogHelper.Error(
                    $"[CmpRepoPaths] CmpRoot does not exist: {resolved} (source={source}). " +
                    "Set Orchestrator:Harness:CmpRepoRoot in appsettings to the local CMP repo path.");
            }
            return resolved;
        }

        private static string FindSiblingCmpRoot()
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir != null)
            {
                var candidate = Path.Combine(dir.FullName, CmpFolderName);
                if (Directory.Exists(candidate))
                {
                    return candidate;
                }
                dir = dir.Parent;
            }
            return null;
        }

        private static string ResolvePythonExecutable()
        {
            var cfg = GlobalContext.Configuration?["Orchestrator:Harness:PythonExecutable"];
            if (!string.IsNullOrWhiteSpace(cfg))
            {
                var fromCfg = ResolvePythonPath(cfg);
                if (fromCfg != null)
                {
                    LogHelper.Info($"[CmpRepoPaths] PythonExecutable={fromCfg} (source=appsettings Orchestrator:Harness:PythonExecutable)");
                    return fromCfg;
                }
                LogHelper.Warn($"[CmpRepoPaths] appsettings PythonExecutable '{cfg}' not found — falling back");
            }

            var env = Environment.GetEnvironmentVariable("HARNESS_PYTHON");
            if (!string.IsNullOrWhiteSpace(env))
            {
                var fromEnv = ResolvePythonPath(env);
                if (fromEnv != null)
                {
                    LogHelper.Info($"[CmpRepoPaths] PythonExecutable={fromEnv} (source=env HARNESS_PYTHON)");
                    return fromEnv;
                }
                LogHelper.Warn($"[CmpRepoPaths] env HARNESS_PYTHON '{env}' not found — falling back");
            }

            var venv = Path.Combine(CmpRoot, ".venv", "Scripts", "python.exe");
            if (File.Exists(venv))
            {
                LogHelper.Info($"[CmpRepoPaths] PythonExecutable={venv} (source=CMP .venv)");
                return venv;
            }

            LogHelper.Warn("[CmpRepoPaths] PythonExecutable=python (source=PATH) — harness deps may be missing");
            return "python";
        }

        /// <summary>
        /// Bare command names (e.g. "python", "py") are returned as-is for PATH lookup;
        /// paths are resolved against the CMP root and must exist.
        /// </summary>
        private static string ResolvePythonPath(string value)
        {
            if (value.IndexOfAny(new[] { '\\', '/' }) < 0)
            {
                return value;
            }
            var full = Path.IsPathRooted(value) ? value : Path.GetFullPath(Path.Combine(CmpRoot, value));
            return File.Exists(full) ? full : null;
        }
    }
}
