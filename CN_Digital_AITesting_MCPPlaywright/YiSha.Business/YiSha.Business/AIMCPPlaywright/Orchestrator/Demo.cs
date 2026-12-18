using Microsoft.Extensions.Configuration;
using System;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    public static class Demo
    {
        private const string Separator = "============================================================";

        public static async Task RunAllDemos()
        {
            var configuration = BuildConfiguration();

            LogHelper.Info("[Demo] 启动 Orchestrator Engine 演示");

            await Demo1_WebApiController_Pattern(configuration);
            await Demo2_BackgroundJob_Pattern(configuration);
            await Demo3_StandaloneExecution_Pattern(configuration);
            await Demo4_BatchExecution_Pattern(configuration);
            await Demo5_ErrorHandling_Pattern(configuration);

            LogHelper.Info("[Demo] 全部演示执行完成");
        }

        private static IConfiguration BuildConfiguration()
        {
            return new ConfigurationBuilder()
                .AddJsonFile("appsettings.json", optional: true)
                .AddEnvironmentVariables()
                .Build();
        }

        public static async Task Demo1_WebApiController_Pattern(IConfiguration configuration)
        {
            LogHelper.Info($"{Separator}");
            LogHelper.Info("[Demo1] WebAPI Controller 模式");
            LogHelper.Info($"{Separator}");

            var engine = new OrchestratorEngine(configuration);
            try
            {
                var result = await engine.ExecuteAsync(
                    testCaseId: 1001,
                    suiteId: 200,
                    environmentId: 10);

                if (result.Success)
                {
                    LogHelper.Info($"[Demo1] 成功: RunGuid={result.RunGuid}, RunHistoryId={result.RunHistoryId}");
                }
                else
                {
                    LogHelper.Error($"[Demo1] 失败: {result.ErrorMessage}");
                }

            }
            finally
            {
                engine.Dispose();
            }

            LogHelper.Info("[Demo1] 完成");
        }

        public static async Task Demo2_BackgroundJob_Pattern(IConfiguration configuration)
        {
            LogHelper.Info($"{Separator}");
            LogHelper.Info("[Demo2] BackgroundJob 模式 (IJobTask)");
            LogHelper.Info($"{Separator}");

            var cts = new CancellationTokenSource(TimeSpan.FromMinutes(30));
            var engine = new OrchestratorEngine(configuration);

            try
            {
                var result = await engine.ExecuteAsync(
                    testCaseId: 1002,
                    suiteId: 300,
                    cancellationToken: cts.Token);

                LogHelper.Info(result.Success
                    ? $"[Demo2] 后台Job执行成功: {result.RunGuid}"
                    : $"[Demo2] 后台Job执行失败: {result.ErrorMessage}");

            }
            catch (OperationCanceledException)
            {
                LogHelper.Warn("[Demo2] 后台Job执行被取消");
            }
            finally
            {
                cts.Dispose();
                engine.Dispose();
            }
        }

        public static async Task Demo3_StandaloneExecution_Pattern(IConfiguration configuration)
        {
            LogHelper.Info($"{Separator}");
            LogHelper.Info("[Demo3] 独立调用模式 (参数化注入)");
            LogHelper.Info($"{Separator}");

            var openAiBaseUrl = configuration["Orchestrator:OpenAI:BaseUrl"]
                ?? "https://api.openai.com/v1";
            var openAiApiKey = configuration["Orchestrator:OpenAI:ApiKey"]
                ?? "sk-your-key-here";
            var mcpBaseUrl = configuration["Orchestrator:MCP:BaseUrl"]
                ?? "https://mcp-server.example.com";

            var engine = new OrchestratorEngine(
                openAiBaseUrl,
                openAiApiKey,
                mcpBaseUrl,
                testCaseBll: new TestCaseBLL(),
                runHistoryBll: new TestCaseRunHistoryEntityBLL(),
                currentRunningBll: new TestCaseCurrentRunningBLL(),
                agentService: new AgentAccountSecretService(),
                envService: new EnvironmentService(),
                executionTraceBll: new ExecutionTraceBLL(),
                runResultBll: new TestCaseRunResultBLL(),
                debugBll: new DebugInfoBLL());

            try
            {
                var result = await engine.ExecuteAsync(
                    testCaseId: 1003,
                    suiteId: 400,
                    environmentId: 20,
                    cancellationToken: CancellationToken.None);

                LogHelper.Info(result.Success
                    ? $"[Demo3] 独立调用成功: RunGuid={result.RunGuid}"
                    : $"[Demo3] 独立调用失败: {result.ErrorMessage}");
            }
            finally
            {
                engine.Dispose();
            }
        }

        public static async Task Demo4_BatchExecution_Pattern(IConfiguration configuration)
        {
            LogHelper.Info($"{Separator}");
            LogHelper.Info("[Demo4] 批量执行模式");
            LogHelper.Info($"{Separator}");

            var batchCases = new[]
            {
                (testCaseId: 1001L, suiteId: 500L, environmentId: 10L),
                (testCaseId: 1002L, suiteId: 500L, environmentId: 10L),
                (testCaseId: 1003L, suiteId: 500L, environmentId: 10L),
            };

            using var semaphore = new SemaphoreSlim(2);
            var tasks = new Task<OrchestratorEngineResult>[batchCases.Length];

            for (int i = 0; i < batchCases.Length; i++)
            {
                var (testCaseId, suiteId, environmentId) = batchCases[i];
                tasks[i] = Task.Run(async () =>
                {
                    await semaphore.WaitAsync();
                    try
                    {
                        using var engine = new OrchestratorEngine(configuration);
                        return await engine.ExecuteAsync(
                            testCaseId, suiteId, environmentId);
                    }
                    finally
                    {
                        semaphore.Release();
                    }
                });
            }

            var results = await Task.WhenAll(tasks);

            foreach (var r in results)
            {
                LogHelper.Info($"[Demo4] TestCaseId={r.TestCaseId}: " +
                    $"{(r.Success ? "PASS" : "FAIL")} - {r.RunGuid}");
            }

            LogHelper.Info("[Demo4] 批量执行完成");
        }

        public static async Task Demo5_ErrorHandling_Pattern(IConfiguration configuration)
        {
            LogHelper.Info($"{Separator}");
            LogHelper.Info("[Demo5] 错误处理和重试模式");
            LogHelper.Info($"{Separator}");

            const int maxRetries = 3;
            var testCaseId = 9999L;

            for (int attempt = 1; attempt <= maxRetries; attempt++)
            {
                using var engine = new OrchestratorEngine(configuration);
                var result = await engine.ExecuteAsync(
                    testCaseId, suiteId: 600, environmentId: 10);

                if (result.Success)
                {
                    LogHelper.Info($"[Demo5] 第{attempt}次尝试成功: {result.RunGuid}");
                    return;
                }

                LogHelper.Warn($"[Demo5] 第{attempt}次尝试失败: {result.ErrorMessage}");

                if (result.ErrorMessage?.Contains("not found") == true)
                {
                    LogHelper.Error("[Demo5] TestCase不存在, 放弃重试");
                    return;
                }

                if (attempt < maxRetries)
                {
                    var delay = TimeSpan.FromSeconds(Math.Pow(2, attempt));
                    LogHelper.Info($"[Demo5] 等待 {delay.TotalSeconds} 秒后重试...");
                    await Task.Delay(delay);
                }
                else
                {
                    LogHelper.Error($"[Demo5] 达到最大重试次数 {maxRetries}, 放弃");
                }
            }
        }
    }
}