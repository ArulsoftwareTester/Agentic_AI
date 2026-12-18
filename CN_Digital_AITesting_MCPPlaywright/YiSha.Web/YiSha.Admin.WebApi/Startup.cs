using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Hosting;
using Microsoft.OpenApi.Models;
using Newtonsoft.Json.Serialization;
using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Admin.WebApi.Controllers;
using YiSha.Admin.WebApi.Filter;
using YiSha.Business.AutoJob;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi
{
    public class Startup
    {
        public IConfiguration Configuration { get; }

        public Startup(IConfiguration configuration, IWebHostEnvironment env)
        {
            Configuration = configuration;
            GlobalContext.LogWhenStart(env);
            GlobalContext.HostingEnvironment = env;
        }

        // This method gets called by the runtime. Use this method to add services to the container.
        public void ConfigureServices(IServiceCollection services)
        {
            services.AddSwaggerGen(config =>
            {
                config.SwaggerDoc("v1", new OpenApiInfo { Title = "AI MCP Playwright Api", Version = "v1" });

                var path = Path.Combine(AppContext.BaseDirectory, "YiSha.Admin.WebApi.xml");//xml文档绝对路径
                config.IncludeXmlComments(path, true);//控制器层注释
                config.OrderActionsBy(o => o.RelativePath);//action 名称排序
                config.OperationFilter<FileUploadOperationFilter>();

                //swagger授权方案定义
                config.AddSecurityDefinition("Bearer",
                    new OpenApiSecurityScheme()
                    {
                        Description = "JWT Authorization header using the Bearer scheme. Example: \"Authorization: Bearer {token}\"",
                        Name = "Authorization",
                        In = ParameterLocation.Header,
                        Type = SecuritySchemeType.Http,
                        Scheme = "bearer",
                        BearerFormat = "JWT"
                    });
                config.AddSecurityRequirement(new OpenApiSecurityRequirement
                {
                    {
                        new OpenApiSecurityScheme
                        {
                            Reference = new OpenApiReference {
                                Type = ReferenceType.SecurityScheme,
                                Id = "Bearer"
                            }
                        },
                        new string[] { }
                    }
                });

            });

            services.AddOptions();
            services.AddCors();
            services.AddControllers(options =>
            {
                options.ModelMetadataDetailsProviders.Add(new ModelBindingMetadataProvider());
                options.Filters.Add<AuthorizeFilterAttribute>();
            }).AddNewtonsoftJson(options =>
            {
                // 返回数据首字母不小写，CamelCasePropertyNamesContractResolver是小写
                options.SerializerSettings.ContractResolver = new DefaultContractResolver();
                // Global: serialize long/long? as JSON string to prevent JS precision loss
                // for Snowflake IDs exceeding Number.MAX_SAFE_INTEGER (e.g., 1009962480182628352)
                options.SerializerSettings.Converters.Add(new YiSha.Util.LongStringConverter());
            });

            services.AddMemoryCache();
            services.AddSingleton<YiSha.Service.AIMCPPlaywright.BuiltinVariableManager>(YiSha.Service.AIMCPPlaywright.BuiltinVariableManager.Instance);
            /* Interactive Case Recorder (v3.0): Singleton — 跨 request 共享录制状态 + 暂停信号
             * Spec: interactive-case-recorder/spec.md §3.1 */
            services.AddSingleton<YiSha.Business.AIMCPPlaywright.RecordingWaiter>();
            services.AddSingleton<YiSha.Business.AIMCPPlaywright.RecordingCoordinator>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.ExecutionPlanService>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.ParameterDependencyService>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.TestCaseVariableService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.SuiteBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.TestCaseBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.TestCaseRunResultBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.BreakingChangeAndTestCaseMappingBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.BatchRunRelationShipBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.TestCaseRunHistoryEntityBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.TestCaseVariableBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.DebugInfoBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.ExecutionTraceBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.CliRunBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.ServiceAccountBLL>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.ServiceAccountService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.WebhookService>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.DebugInfoService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.FailurePatternBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.FailureAnalysisBLL>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.FailureAnalysisService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.DashboardBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.VariableTraceBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.ILockStatusProvider, YiSha.Business.AIMCPPlaywright.LockStatusProvider>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.IStepLockProcessor, YiSha.Business.AIMCPPlaywright.StepLockProcessor>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.IBatchLockProcessor, YiSha.Business.AIMCPPlaywright.BatchLockProcessor>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.VariableDependencyGraphService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.PreprocessService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.PreprocessScopeResolver>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.DependencyResolverService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.TestCaseEnqueueService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.LockVariableReplacementService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.LockTestCaseQueryBLL>();
            services.AddScoped<YiSha.Service.AIMCPPlaywright.TestCaseService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.LoginMutexTriggerService>();
            /* StepwiseSedimentation Task 1: CapabilityLearned 能力沉淀 DI 注册
             * Spec: stepwise-sedimentation/spec.md §3.1 / §7.6 */
            services.AddScoped<YiSha.Service.AIMCPPlaywright.CapabilityLearnedService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL>();
            /* ghost-intent-hint-and-smart-tips Phase 1: SmartHint (Ghost Intent Hint) DI registration.
             * Spec: ghost-intent-hint-and-smart-tips/spec.md §"Ghost Hint API Endpoint".
             * Reuses already-registered TestCaseRunHistoryEntityService + DebugInfoService. */
            services.AddScoped<YiSha.Business.AIMCPPlaywright.SmartHintBLL>();
            /* AI Native Project Host (rebuild-home-and-add-ai-native-project-host spec):
             * ProjectHost BLL + Service — hosts AI Native project pipeline (Wave 1..5 + Post-Wave). */
            services.AddScoped<YiSha.Service.AIMCPPlaywright.ProjectHostService>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.ProjectHostBLL>();

            /* P-WorkflowIoC (unified-input-wizard spec): IoC dispatcher for
             * upload-time + breaking-change AI workflow calls. Replaces scattered
             * `new DifyWorkFlowHelper(...)` call sites with a single dispatch point.
             * Scope: upload + breaking-change ONLY — does NOT touch test-step
             * execution (OrchestratorStepExecutor / OrchestratorEngine).
             * Concrete handlers registered below as they are migrated. */
            services.AddScoped<YiSha.Business.AIMCPPlaywright.AIWorkFlowBLL>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.Workflow.WorkflowOrchestrator>();
            // P-WorkflowIoC: OntologyBLL for BreakingChange handlers (impact context pre-filter).
            services.AddScoped<YiSha.Business.AIMCPPlaywright.OntologyBLL>();
            // HarnessBLL — starts the Python semantic harness pipeline as a
            // subprocess and exposes status/log polling endpoints for HarnessConsole.
            services.AddScoped<YiSha.Business.AIMCPPlaywright.HarnessBLL>();
            // IWorkflowHandler implementations — registered as IWorkflowHandler so
            // WorkflowOrchestrator receives them via IEnumerable<IWorkflowHandler>.
            // Each handler declares its SupportedWorkFlows; orchestrator dispatches by enum.
            services.AddScoped<YiSha.Business.AIMCPPlaywright.Workflow.IWorkflowHandler, YiSha.Business.AIMCPPlaywright.Workflow.BreakingChangeUpdateHandler>();
            services.AddScoped<YiSha.Business.AIMCPPlaywright.Workflow.IWorkflowHandler, YiSha.Business.AIMCPPlaywright.Workflow.BreakingChangeAddHandler>();

            services.AddHostedService<StartupConsistencyCheckService>();
            /* Task 2 SubTask 2.3: DiagnosticWorker — scans FailedDiagnosticPending
             * cases every 60s, calls FailureAnalysisBLL.GetAiSuggestionAsync,
             * stores DiagnosticReport, transitions to FailedDiagnosticReady.
             * Spec: restore-llm-fallback-with-throttling-and-incremental-harness.
             * No-op when ENABLE_DIAGNOSTIC_CLOSED_LOOP is unset (scan returns 0 rows). */
            services.AddHostedService<DiagnosticWorker>();
            services.AddDataProtection().PersistKeysToFileSystem(new DirectoryInfo(GlobalContext.HostingEnvironment.ContentRootPath + Path.DirectorySeparatorChar + "DataProtection"));

            // 1. 读取环境
            var environment =
                Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT")
                ?? "Development";
            // 2. 加载配置文件
            var configuration = new ConfigurationBuilder()
                .SetBasePath(Directory.GetCurrentDirectory())
                .AddJsonFile("appsettings.json", optional: false)
                .AddJsonFile($"appsettings.{environment}.json", optional: true)
                .AddEnvironmentVariables()
                .Build();
            // 3. 读取连接字符串
            var systemConfig = new SystemConfig();
            var testingCopilotConfig = new TestingCopilotConfig();
            var cloudServiceContainerConfig = new CloudServiceContainerConfig();
            var featureConfig = new FeatureConfig();
            configuration.GetSection("SystemConfig").Bind(systemConfig);
            configuration.GetSection("TestingCopilotConfig").Bind(testingCopilotConfig);
            configuration.GetSection("CloudServiceContainerConfig").Bind(cloudServiceContainerConfig);
            configuration.GetSection("FeatureConfig").Bind(featureConfig);
            
            // ============================================================
            // 从环境变量覆盖配置 (优先级: 环境变量 > appsettings.json)
            // appsettings.json 中的配置作为默认值，环境变量可选覆盖
            // ============================================================
            
            // 数据库连接字符串 - 环境变量可选覆盖
            var dbConnStr = Environment.GetEnvironmentVariable("CONNECTIONSTRINGS_YISHADB");
            if (!string.IsNullOrEmpty(dbConnStr))
            {
                systemConfig.DBConnectionString = dbConnStr;
            }
            
            // CORS 允许站点 - 环境变量可选覆盖
            var corsSite = Environment.GetEnvironmentVariable("SYSTEMCONFIG_ALLOWCORSSITE");
            if (!string.IsNullOrEmpty(corsSite))
            {
                systemConfig.AllowCorsSite = corsSite;
            }

            // M8 — internal service-to-service API token (semantic feedback API).
            // Env var override takes precedence over appsettings.json so the prod
            // secret never has to live in the repo. Empty = auth disabled (rejects all).
            var internalApiToken = Environment.GetEnvironmentVariable("SYSTEMCONFIG_INTERNALAPITOKEN");
            if (!string.IsNullOrEmpty(internalApiToken))
            {
                systemConfig.InternalApiToken = internalApiToken;
            }
            
            // Orchestrator MCP 配置 - 环境变量可选覆盖
            var mcpBaseUrl = Environment.GetEnvironmentVariable("ORCHESTRATOR_MCP_BASEURL");
            // Unified MCP server endpoint for all platforms (Web/Playwright + Android/iOS Appium). Internal routing handled in Python MCP server.
            var playwrightEndpoint = Environment.GetEnvironmentVariable("ORCHESTRATOR_MCP_PLAYWRIGHTENDPOINT");
            var oneformaEndpoint = Environment.GetEnvironmentVariable("ORCHESTRATOR_MCP_ONEFORMAENDPOINT");
            var webApiBaseUrl = Environment.GetEnvironmentVariable("ORCHESTRATOR_MCP_WEBAPIBASEURL");
            
            if (!string.IsNullOrEmpty(mcpBaseUrl))
            {
                configuration["Orchestrator:MCP:BaseUrl"] = mcpBaseUrl;
            }
            if (!string.IsNullOrEmpty(playwrightEndpoint))
            {
                configuration["Orchestrator:MCP:PlaywrightMcpEndpoint"] = playwrightEndpoint;
            }
            if (!string.IsNullOrEmpty(oneformaEndpoint))
            {
                configuration["Orchestrator:MCP:OneFormaMcpEndpoint"] = oneformaEndpoint;
            }
            if (!string.IsNullOrEmpty(webApiBaseUrl))
            {
                configuration["Orchestrator:MCP:WebApiBaseUrl"] = webApiBaseUrl;
            }
            
            // Orchestrator OpenAI 配置 - 环境变量可选覆盖
            var openAiBaseUrl = Environment.GetEnvironmentVariable("ORCHESTRATOR_OPENAI_BASEURL");
            var openAiApiKey = Environment.GetEnvironmentVariable("ORCHESTRATOR_OPENAI_APIKEY");
            var openAiApiType = Environment.GetEnvironmentVariable("ORCHESTRATOR_OPENAI_APITYPE");
            var openAiApiVersion = Environment.GetEnvironmentVariable("ORCHESTRATOR_OPENAI_APIVERSION");
            var openAiDeploymentName = Environment.GetEnvironmentVariable("ORCHESTRATOR_OPENAI_DEPLOYMENTNAME");
            
            if (!string.IsNullOrEmpty(openAiBaseUrl))
            {
                configuration["Orchestrator:OpenAI:BaseUrl"] = openAiBaseUrl;
            }
            if (!string.IsNullOrEmpty(openAiApiKey))
            {
                configuration["Orchestrator:OpenAI:ApiKey"] = openAiApiKey;
            }
            if (!string.IsNullOrEmpty(openAiApiType))
            {
                configuration["Orchestrator:OpenAI:ApiType"] = openAiApiType;
            }
            if (!string.IsNullOrEmpty(openAiApiVersion))
            {
                configuration["Orchestrator:OpenAI:ApiVersion"] = openAiApiVersion;
            }
            if (!string.IsNullOrEmpty(openAiDeploymentName))
            {
                configuration["Orchestrator:OpenAI:DeploymentName"] = openAiDeploymentName;
            }
            
            GlobalContext.SystemConfig = systemConfig;
            GlobalContext.TestingCopilotConfig = testingCopilotConfig;
            GlobalContext.CloudServiceContainerConfig = cloudServiceContainerConfig;
            GlobalContext.FeatureConfig = featureConfig;
            GlobalContext.Services = services;
            GlobalContext.Configuration = configuration;
        }

        // This method gets called by the runtime. Use this method to configure the HTTP request pipeline.
        public void Configure(IApplicationBuilder app, IWebHostEnvironment env)
        {
            if (env.IsDevelopment())
            {
                GlobalContext.SystemConfig.Debug = true;
                app.UseDeveloperExceptionPage();
            }
            else
            {
                app.UseDeveloperExceptionPage();
            }

            string resource = Path.Combine(env.ContentRootPath, "Resource");
            FileHelper.CreateDirectory(resource);
            string staticFile = Path.Combine(env.ContentRootPath, "StaticFile");

            app.UseStaticFiles(new StaticFileOptions
            {
                OnPrepareResponse = GlobalContext.SetCacheControl
            });
            app.UseStaticFiles(new StaticFileOptions
            {
                RequestPath = "/Resource",
                FileProvider = new PhysicalFileProvider(resource),
                OnPrepareResponse = GlobalContext.SetCacheControl
            });
            app.UseStaticFiles(new StaticFileOptions
            {
                RequestPath = "/StaticFile",
                FileProvider = new PhysicalFileProvider(staticFile),
                OnPrepareResponse = GlobalContext.SetCacheControl
            });

            app.UseMiddleware(typeof(GlobalExceptionMiddleware));

            // CORS origins 从 appsettings.json SystemConfig:AllowCorsSite 读取
            var corsOrigins = Configuration.GetSection("SystemConfig:AllowCorsSite").Value
                ?.Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(o => o.Trim())
                .ToArray() ?? new[] { "http://localhost:5173" };
            app.UseCors(builder =>
            {
                builder.AllowAnyHeader().AllowAnyMethod().AllowCredentials()
                    .WithOrigins(corsOrigins);
            });
            app.UseDeveloperExceptionPage();
            app.UseSwagger(c =>
            {
                c.RouteTemplate = "api-doc/{documentName}/swagger.json";
            });
            app.UseSwaggerUI(c =>
            {
                c.RoutePrefix = "api-doc";
                c.SwaggerEndpoint("v1/swagger.json", "AI MCP Playwright Api v1");
            });
            app.UseMiddleware<YiSha.Admin.WebApi.Middleware.CamelCaseToPascalCaseMiddleware>();

            app.UseRouting();
            app.UseEndpoints(endpoints =>
            {
                endpoints.MapControllerRoute("default", "{controller=ApiHome}/{action=Index}/{id?}");
                endpoints.MapControllerRoute("api", "api/{controller}/{action}/{id?}");
            });
            GlobalContext.ServiceProvider = app.ApplicationServices;
            if (GlobalContext.SystemConfig.IsEnableAutoJob)
            {
                new JobCenter().Start(); // 定时任务
            }
            //Task.Run(async () =>
            //{
            //    await new UpdateTestCaseRunResultToBatchDetailJob().Start();
            //});
        }
    }
}
