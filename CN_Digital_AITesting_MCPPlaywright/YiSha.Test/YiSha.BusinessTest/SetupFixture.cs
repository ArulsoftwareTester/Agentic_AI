using System;
using System.Collections.Generic;
using System.IO;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using NUnit.Framework;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.BusinessTest
{
    /// <summary>
    /// Assembly-level setup fixture for YiSha.BusinessTest.
    ///
    /// Runs ONCE before any test in the assembly. This is required because:
    ///   - IdGeneratorHelper has a static constructor that reads
    ///     GlobalContext.SystemConfig.SnowFlakeWorkerId
    ///   - Operator.Instance has a field initializer that reads
    ///     GlobalContext.Configuration
    ///   - Operator.Current() reads GlobalContext.ServiceProvider
    ///
    /// If any test accesses these singletons BEFORE GlobalContext is initialized,
    /// the static constructor throws TypeInitializationException, which is then
    /// cached forever for that AppDomain → all subsequent tests fail.
    ///
    /// P-Fix (2026-07-20): Previously, only OrchestratorTemplateHashP5Tests had
    /// a [OneTimeSetUp] for GlobalContext init, but it ran AFTER other tests already
    /// triggered the IdGeneratorHelper static constructor. Moving to assembly-level
    /// [SetUpFixture] ensures correct ordering.
    ///
    /// P-Fix-Credential-Centralization (2026-08-03): DBConnectionString now loaded
    /// from WebApi/appsettings.json (single source of truth per spec
    /// git-history-credential-scrub/spec.md §Part A). Removed hardcoded password.
    /// Resolution order:
    ///   1. Env var HARNESS_DB_CONN_STR (highest priority, used by CI)
    ///   2. WebApi/appsettings.json → SystemConfig:DBConnectionString
    /// </summary>
    [SetUpFixture]
    public class SetupFixture
    {
        [OneTimeSetUp]
        public void OneTimeSetUp()
        {
            if (GlobalContext.SystemConfig == null)
            {
                GlobalContext.SystemConfig = new SystemConfig
                {
                    DBProvider = "SqlServer",
                    DBConnectionString = ResolveDbConnectionString(),
                    // EF Core requires CommandTimeout > 0; default int (0) throws InvalidOperationException
                    DBCommandTimeout = 30
                };
            }

            /* Operator.Instance field initializer reads GlobalContext.Configuration
             * to get SystemConfig:LoginProvider. Without this, NullReferenceException
             * is thrown when BaseCreateEntity.Create() calls Operator.Instance.Current(). */
            if (GlobalContext.Configuration == null)
            {
                GlobalContext.Configuration = new ConfigurationBuilder()
                    .AddInMemoryCollection(new Dictionary<string, string>
                    {
                        ["SystemConfig:LoginProvider"] = "WebApi"
                    })
                    .Build();
            }

            /* Operator.Current() accesses GlobalContext.ServiceProvider.GetService<IHttpContextAccessor>().
             * Without ServiceProvider, hca is null → hca.HttpContext throws NullReferenceException.
             * Register IHttpContextAccessor with default HttpContextAccessor (HttpContext is null
             * in tests → Current() returns null → BaseCreatorId defaults to 0, which is fine). */
            if (GlobalContext.ServiceProvider == null)
            {
                var services = new ServiceCollection();
                services.AddSingleton<IHttpContextAccessor, HttpContextAccessor>();
                GlobalContext.ServiceProvider = services.BuildServiceProvider();
            }
        }

        [OneTimeTearDown]
        public void OneTimeTearDown()
        {
        }

        /// <summary>
        /// Resolve DB connection string from env var or WebApi/appsettings.json.
        /// Per spec git-history-credential-scrub/spec.md §Part A, appsettings.json
        /// is the single source of truth — no hardcoded credentials in test code.
        ///
        /// Resolution order:
        ///   1. Env var HARNESS_DB_CONN_STR (CI/CD override)
        ///   2. WebApi/appsettings.json → SystemConfig:DBConnectionString
        /// Throws if neither source provides a value.
        /// </summary>
        private static string ResolveDbConnectionString()
        {
            // 1. Env var (CI/CD override)
            var envConnStr = System.Environment.GetEnvironmentVariable("HARNESS_DB_CONN_STR");
            if (!string.IsNullOrWhiteSpace(envConnStr))
            {
                return envConnStr;
            }

            // 2. WebApi/appsettings.json — walk up from test bin dir to find repo root
            //    Test bin:  cn_digital_aitesting_mcpplaywright/YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0
            //    WebApi:    cn_digital_aitesting_mcpplaywright/YiSha.Web/YiSha.Admin.WebApi/appsettings.json
            string baseDir = TestContext.CurrentContext.TestDirectory;
            string repoRoot = baseDir;
            for (int i = 0; i < 6; i++)
            {
                if (Directory.Exists(Path.Combine(repoRoot, "YiSha.Web", "YiSha.Admin.WebApi")))
                {
                    break;
                }
                repoRoot = Path.GetFullPath(Path.Combine(repoRoot, ".."));
            }
            string appsettingsPath = Path.Combine(repoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "appsettings.json");
            if (!File.Exists(appsettingsPath))
            {
                throw new FileNotFoundException(
                    $"Cannot find WebApi/appsettings.json for DB connection string. " +
                    $"Searched from: {baseDir} up to: {repoRoot}. " +
                    $"Set env var HARNESS_DB_CONN_STR as fallback.");
            }

            var config = new ConfigurationBuilder()
                .AddJsonFile(appsettingsPath, optional: false)
                .Build();
            string connStr = config["SystemConfig:DBConnectionString"];
            if (string.IsNullOrWhiteSpace(connStr))
            {
                throw new InvalidOperationException(
                    $"SystemConfig:DBConnectionString is empty in {appsettingsPath}. " +
                    "Set it in appsettings.json or via env var HARNESS_DB_CONN_STR.");
            }
            return connStr;
        }
    }
}
