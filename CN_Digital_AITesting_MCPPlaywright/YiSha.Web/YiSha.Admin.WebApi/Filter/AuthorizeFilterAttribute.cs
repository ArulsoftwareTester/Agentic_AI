using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using System.Reflection;
using Microsoft.AspNetCore.Mvc.Filters;
using Microsoft.Extensions.DependencyInjection;
using Newtonsoft.Json;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.SystemManage;
using YiSha.Entity.SystemManage;
using YiSha.Enum;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Web.Code;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 验证token和记录日志
    /// </summary>
    public class AuthorizeFilterAttribute : ActionFilterAttribute
    {
        /// <summary>
        /// 忽略token的方法
        /// </summary>
        public static readonly string[] IgnoreToken = { "/User/Login", "/api/DebugInfo/RunMigration", "/DebugInfo/RunMigration"
                , "/CloudService/GetContainerGroup"
                , "/File/UploadFileTxt"
                , "/TestCaseRunResult/UploadFileTxt"
                , "/TestCaseRunResult/UploadFileScreenshot"
                , "/TestCaseRunResult/UploadFileScreenshot"
                , "/TestCaseRunResult/Create"
                , "/TestCaseRunResult/GetLastDomeFileUrl"
                , "/TestCase/GetLockTestCaseScript"
                , "/TestCaseRunResult/GetList"
                , "/Project/Get", "/api/Project/Get"
                , "/Cli/Projects", "/api/Cli/Projects"
                , "/Cli/Modules", "/api/Cli/Modules"
                , "/Cli/Suites", "/api/Cli/Suites"
                , "/Cli/Environments", "/api/Cli/Environments"
                , "/Cli/Run", "/api/Cli/Run"
                , "/Cli/Run/"
                , "/Cli/Trigger", "/api/Cli/Trigger"
                , "/Cli/SaveVideoUrl", "/api/Cli/SaveVideoUrl"
                // LMSL — AuditDomRecord API is called by MCP server (trusted internal)
                , "/api/auditdom/record", "/api/auditdom/latest", "/api/auditdom/max-captured", "/api/auditdom/unmerged", "/api/auditdom/mark-merged"
                // P2.1 — CaseRun.complete is called by MCP close_browser (trusted internal)
                , "/api/caserun/complete"
                // P1.2 — CapabilityGap API: MCP fire-and-forget 上报 + 开发者 curl 查询
                // Controller 已标 [AllowAnonymous]，但全局过滤器不识别，需显式加入白名单。
                // 用 "/api/capabilitygap/" 前缀匹配所有子路由（record/list/summary/{id}/resolve/reopen）
                , "/api/capabilitygap/"
                // StepwiseSedimentation Phase 2 — CapabilityLearned API: MCP writer fire-and-forget 上报 + 执行侧 fast-path 查询
                // Controller 已标 [AllowAnonymous]，但全局过滤器不识别，需显式加入白名单。
                // 用 "/api/capabilitylearned/" 前缀匹配所有子路由（upsert/query/list/{id}/strengthen/{id}/degrade）
                , "/api/capabilitylearned/"
                // ghost-intent-hint-and-smart-tips Phase 1: SmartHint API — frontend calls /api/smarthint/ghost
                // on case load. Whitelisted so the call succeeds even when the request reaches the API without a
                // bearer token (the BLL only reads run history, no writes). Prefix covers ghost + future daily.
                , "/api/smarthint/"
                // scenario-coverage-validator: ScenarioReview API — frontend ScenarioReviewTab calls
                // /api/scenario-review/{projectId}/draft and /reviewed without a bearer token (the BLL only
                // reads/writes JSON files under notes/{project}/harness/, no DB writes). Prefix covers all sub-routes.
                , "/api/scenario-review/"
                // DEV-ONLY: allow automated case triggering without token for local debugging.
                // Remove before production deployment.
                , "/TestCase/CreateTestCaseStandardRun"
                // Ontology API: frontend wizard calls /api/ontology/* without a bearer token (load/infer/save/upload/triples/raw-yaml).
                // Controller 已标 [AllowAnonymous]，但全局过滤器不识别，需显式加入白名单。
                , "/api/ontology/"
                // CQ Inventory API: frontend CqInventory page calls /api/cq/inventory
                // without a bearer token (reads notes/{project}/harness/cq_*.json, no DB writes).
                // Controller 已标 [AllowAnonymous]，但全局过滤器不识别，需显式加入白名单。
                , "/api/cq/"
                // M8 — SemanticFeedback API: C# runtime reports selector failures back to
                // the harness. Trusted internal caller (no JWT) — secured by the
                // X-Internal-Token header checked inside the controller. Prefix covers
                // all sub-routes (semantic-feedback + future precheck/rerun endpoints).
                , "/api/aimcpplaywright/"
                // Harness API: frontend HarnessConsole calls /api/Harness/* (Start/Status/Cancel/Recent)
                // to launch the Python semantic harness pipeline. Whitelisted so the call succeeds
                // even if the user's JWT expired mid-session (the BLL only spawns a subprocess, no DB writes).
                , "/api/Harness/"
                // Dashboard API: frontend Home + HarnessConsole call /Dashboard/GetDashboardStatistics +
                // /Dashboard/GetPipelineRunReport to render the pipeline run report (read-only reads from
                // notes/{project}/harness/pipeline_run_report.json, no DB writes). Whitelisted so the page
                // works for anonymous operators monitoring a long-running pipeline without logging in.
                , "/Dashboard/"
                // spec: harness-business-content-persist-to-db EF-migration
                // Python harness pipeline calls these endpoints to persist
                // semantic snapshot to ProjectEntity via EF Core (replaces
                // direct SQL UPDATE in db_persistence.py). Whitelisted because
                // the Python subprocess has no JWT — it runs as a background
                // worker spawned by HarnessBLL.StartPipeline. Without this,
                // the global AuthorizeFilter returns "Not logged in" and the
                // snapshot never reaches the DB (ProjectEntity.SemanticSnapshotJson
                // stays NULL). Read endpoint is also whitelisted so the MCP
                // executor can fetch the snapshot cross-machine without a token.
                , "/Project/SaveSemanticSnapshot"
                , "/Project/GetSemanticSnapshot"
                // spec: harness-console-ux-fixes Task 1 — Step 2 form inputs persistence
                // (also covered by the /api/Harness/ prefix whitelist above, but
                // listed explicitly so the intent is documented and the routes
                // remain whitelisted even if the prefix entry is reordered).
                , "/api/Harness/SaveInputs"
                , "/api/Harness/LoadInputs"
                // spec: harness-console-ux-fixes Task 9 — clean intermediate JSON artifacts
                // (also covered by the /api/Harness/ prefix whitelist above; listed
                // explicitly for the same reason as SaveInputs/LoadInputs).
                , "/api/Harness/CleanProjectArtifacts"
                // Theme 5 auto-execute: Python pipeline Stage 12 calls
                // /TestCase/EnqueueAllForProject (attribute-routed, no /api/
                // prefix) to transition imported cases from RunResult=NotRun to
                // RunStatus=NoStart so AutoJob can pick them up. Whitelisted
                // because the Python subprocess has no JWT — it runs as a
                // background worker spawned by HarnessBLL.StartPipeline. Without
                // this, the global AuthorizeFilter returns "Not logged in" and
                // imported cases stay in NotRun (the 164/167 silent-NotRun bug).
                , "/TestCase/EnqueueAllForProject"
                // P-ValidationPersist (Option C, 2026-08-24): Python pipeline
                // Stage 7a.5 calls /TestCaseValidation/Upsert to persist
                // whole_case_validation results to TestCaseValidationEntity via
                // EF Core. GET endpoints are also called by the frontend UI
                // (case detail page Validation section). Whitelisted because
                // the Python subprocess has no JWT — it runs as a background
                // worker spawned by HarnessBLL.StartPipeline. Prefix covers all
                // sub-routes (Upsert/GetByTestCaseId/GetListByProjectId/
                // GetListByHarnessRunGuid/DeleteByTestCaseId).
                , "/TestCaseValidation/"
        };

        /// <summary>
        /// 异步接口日志
        /// </summary>
        /// <param name="context"></param>
        /// <param name="next"></param>
        /// <returns></returns>
        public override async Task OnActionExecutionAsync(ActionExecutingContext context, ActionExecutionDelegate next)
        {
            Stopwatch sw = new Stopwatch();
            sw.Start();

            // 跳过 OPTIONS 请求（CORS 预检请求）
            //if (context.HttpContext.Request.Method.Equals("OPTIONS", StringComparison.OrdinalIgnoreCase))
            //{
            //    await next();
            //    return;
            //}

            string authHeader = context.HttpContext.Request.Headers["Authorization"].ParseToString();
            string token = !string.IsNullOrEmpty(authHeader) && authHeader.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase)
                ? authHeader.Substring(7).Trim()
                : authHeader;
            OperatorInfo user = null;

            if (!string.IsNullOrEmpty(token) && token.StartsWith("mcp_sk_"))
            {
                var serviceAccountBLL = context.HttpContext.RequestServices.GetService<ServiceAccountBLL>();
                if (serviceAccountBLL != null)
                {
                    var validateResult = await serviceAccountBLL.ValidateApiKeyAsync(token);
                    if (validateResult.Tag == 1 && validateResult.Data != null)
                    {
                        var sa = validateResult.Data;
                        user = new OperatorInfo
                        {
                            UserId = sa.Id,
                            UserName = sa.Name ?? "ServiceAccount",
                            RealName = sa.Name ?? "ServiceAccount",
                            IsSystem = 0,
                            RoleIds = sa.RoleIds,
                            ProjectIds = sa.ProjectId.ToString(),
                            ApiToken = token
                        };
                    }
                }
            }
            else
            {
                user = await Operator.Instance.Current(token);
            }
            if (user != null)
            {
                // 根据传入的Token，设置CustomerId
                if (context.ActionArguments != null && context.ActionArguments.Count > 0)
                {
                    var firstArgument = context.ActionArguments.FirstOrDefault();
                    if (firstArgument.Value != null)
                    {
                        PropertyInfo property = firstArgument.Value.GetType().GetProperty("Token");
                        if (property != null)
                        {
                            property.SetValue(firstArgument.Value, token, null);
                        }
                        switch (context.HttpContext.Request.Method.ToUpper())
                        {
                            case "GET":
                                break;

                            case "POST":
                                property = firstArgument.Value.GetType().GetProperty("CustomerId");
                                if (property != null)
                                {
                                    property.SetValue(firstArgument.Value, user.UserId, null);
                                }
                                break;
                        }
                    }
                }
            }
            else
            {
                var requestPath = context.HttpContext.Request.Path.Value;
                bool isIgnored = IgnoreToken.Any(t => requestPath == t || requestPath.StartsWith(t));
                if (!isIgnored)
                {
                    TData obj = new TData();
                    obj.Message = "Not logged in or login expired";
                    obj.Tag = 0;
                    context.Result = new JsonResult(obj);
                    return;
                }
            }
            var resultContext = await next();

            sw.Stop();

            #region 保存日志
            LogApiEntity logApiEntity = new LogApiEntity();
            logApiEntity.ExecuteUrl = context.HttpContext.Request.Path;
            logApiEntity.LogStatus = OperateStatusEnum.Success.ParseToInt();

            #region 获取Post参数
            switch (context.HttpContext.Request.Method.ToUpper())
            {
                case "GET":
                    logApiEntity.ExecuteParam = context.HttpContext.Request.QueryString.Value.ParseToString();
                    break;

                case "POST":
                    if (context.ActionArguments?.Count > 0)
                    {
                        logApiEntity.ExecuteUrl += context.HttpContext.Request.QueryString.Value.ParseToString();
                        logApiEntity.ExecuteParam = TextHelper.GetSubString(JsonConvert.SerializeObject(context.ActionArguments), 4000);
                    }
                    else
                    {
                        logApiEntity.ExecuteParam = context.HttpContext.Request.QueryString.Value.ParseToString();
                    }
                    break;
            }
            #endregion

            if (resultContext.Exception != null)
            {
                #region 异常获取
                StringBuilder sbException = new StringBuilder();
                Exception exception = resultContext.Exception;
                sbException.AppendLine(exception.Message);
                while (exception.InnerException != null)
                {
                    sbException.AppendLine(exception.InnerException.Message);
                    exception = exception.InnerException;
                }
                sbException.AppendLine(TextHelper.GetSubString(resultContext.Exception.StackTrace, 8000));
                #endregion

                logApiEntity.ExecuteResult = sbException.ToString();
                logApiEntity.LogStatus = OperateStatusEnum.Fail.ParseToInt();
            }
            else
            {
                ObjectResult result = context.Result as ObjectResult;
                if (result != null)
                {
                    logApiEntity.ExecuteResult = JsonConvert.SerializeObject(result.Value);
                    logApiEntity.LogStatus = OperateStatusEnum.Success.ParseToInt();
                }
            }
            if (user != null)
            {
                logApiEntity.BaseCreatorId = user.UserId;
            }
            logApiEntity.ExecuteParam = TextHelper.GetSubString(logApiEntity.ExecuteParam, 4000);
            logApiEntity.ExecuteResult = TextHelper.GetSubString(logApiEntity.ExecuteResult, 4000);
            logApiEntity.ExecuteTime = sw.ElapsedMilliseconds.ParseToInt();

            Func<Task> taskAction = async () =>
             {
                 logApiEntity.BaseCreatorId = logApiEntity.BaseCreatorId ?? 0;

                 try
                 {
                     await new LogApiBLL().SaveForm(logApiEntity);
                 }
                 catch (Exception ex)
                 {
                     LogHelper.Error(ex);
                 }
             };
            AsyncTaskHelper.StartTask(taskAction);
            #endregion
        }
    }
}
