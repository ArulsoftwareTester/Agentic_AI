using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Workflow
{
    /// <summary>
    /// IoC dispatcher for AI workflow calls. Replaces the scattered
    /// `new DifyWorkFlowHelper(...)` + `CallWorkFlow(...)` pattern with a
    /// single dispatch point: handlers register by WorkFlowEnum, and the
    /// orchestrator routes ("到了谁谁执行" — whoever is registered for the
    /// requested enum executes).
    ///
    /// Migration strategy (per spec + user directive):
    ///   - Each legacy Dify call site is replaced by
    ///     `await orchestrator.DispatchAsync(workFlowEnum, ctx, ct)`.
    ///   - Thin-wrapper handlers preserve EXACT current behavior (no logic change).
    ///   - Only upload + breaking-change handlers inject new ontology behavior.
    ///   - DifyWorkFlowHelper remains available for handlers to call internally;
    ///     this orchestrator does NOT remove it, only abstracts the dispatch.
    ///
    /// Scope: upload-time + breaking-change workflows only. Does NOT govern
    /// test-step execution (OrchestratorStepExecutor / OrchestratorEngine).
    /// </summary>
    public class WorkflowOrchestrator
    {
        private readonly Dictionary<WorkFlowEnum, IWorkflowHandler> _handlers;

        /// <summary>
        /// DI constructor. Resolves all registered IWorkflowHandler instances
        /// and indexes them by SupportedWorkFlows. If two handlers claim the
        /// same WorkFlowEnum, the LAST one registered wins (logged as warning).
        /// </summary>
        public WorkflowOrchestrator(IEnumerable<IWorkflowHandler> handlers)
        {
            _handlers = new Dictionary<WorkFlowEnum, IWorkflowHandler>();

            foreach (var handler in handlers ?? Enumerable.Empty<IWorkflowHandler>())
            {
                foreach (var flow in handler.SupportedWorkFlows ?? Array.Empty<WorkFlowEnum>())
                {
                    if (_handlers.ContainsKey(flow))
                    {
                        LogHelper.Warn(
                            $"[WorkflowOrchestrator] Duplicate handler for {flow}: " +
                            $"'{handler.GetType().Name}' overrides '{_handlers[flow].GetType().Name}'. " +
                            "Review DI registration to avoid shadowing.");
                    }
                    _handlers[flow] = handler;
                }
            }

            LogHelper.Info(
                $"[WorkflowOrchestrator] Registered {_handlers.Count} workflow dispatch(es) " +
                $"across {handlers?.Count() ?? 0} handler(s): " +
                string.Join(", ", _handlers.Keys.Select(k => k.ToString())));
        }

        /// <summary>
        /// Dispatch to the handler registered for <paramref name="flow"/>.
        /// Returns Unsupported if no handler is registered (callers should
        /// treat Unsupported as a configuration gap, not a runtime error).
        /// </summary>
        public async Task<WorkflowResult> DispatchAsync(
            WorkFlowEnum flow,
            WorkflowContext ctx,
            CancellationToken ct = default)
        {
            if (ctx == null)
            {
                return WorkflowResult.Error("WorkflowContext is null");
            }

            if (!_handlers.TryGetValue(flow, out var handler))
            {
                LogHelper.Warn(
                    $"[WorkflowOrchestrator] No handler registered for {flow} " +
                    $"(projectId={ctx.ProjectId}, runGuid={ctx.RunGuid}). " +
                    "Falling back to caller's legacy path or returning Unsupported.");
                return WorkflowResult.Unsupported(
                    $"No IWorkflowHandler registered for WorkFlowEnum.{flow}. " +
                    "Register a handler in Startup.ConfigureServices.");
            }

            var handlerName = handler.GetType().Name;
            LogHelper.Info(
                $"[WorkflowOrchestrator] Dispatch {flow} → {handlerName} " +
                $"(projectId={ctx.ProjectId}, runGuid={ctx.RunGuid})");

            try
            {
                return await handler.ExecuteAsync(ctx, ct);
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                throw; // caller-initiated cancel — propagate
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[WorkflowOrchestrator] {handlerName} threw on {flow} " +
                    $"(projectId={ctx.ProjectId}, runGuid={ctx.RunGuid}): {ex.Message}",
                    ex);
                return WorkflowResult.Error(
                    $"{handlerName} failed: {ex.Message}");
            }
        }

        /// <summary>True if a handler is registered for the given flow.</summary>
        public bool CanHandle(WorkFlowEnum flow) => _handlers.ContainsKey(flow);

        /// <summary>Enumerate all registered flows (for diagnostics / UI).</summary>
        public IReadOnlyCollection<WorkFlowEnum> RegisteredFlows => _handlers.Keys;
    }
}
