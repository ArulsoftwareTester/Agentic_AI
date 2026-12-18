import type { ReactNode } from 'react';
import { Typography, Tag, Tooltip, Progress, Alert } from 'antd';
import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  ToolOutlined,
  ThunderboltOutlined,
  SafetyCertificateOutlined,
  CloudServerOutlined,
  FileSearchOutlined,
  ApiOutlined,
} from '@ant-design/icons';
import docStyles from '../Documentation/index.module.less';

interface Task {
  id: string;
  date: string;
  title: string;
  problem: string;
  fix: string;
  verify: string;
  files: string;
  status: 'pending' | 'in-progress' | 'done';
}

interface Phase {
  id: string;
  title: string;
  goal: string;
  priority: 'critical' | 'high' | 'medium';
  icon: ReactNode;
  color: string;
  tasks: Task[];
}

const TODAY = '2026-08-11';

const phases: Phase[] = [
  // ════════════════════════════════════════════════════════════════════════
  // Phase 1: Cases-Only Mode — Harness Without Source Code
  // ════════════════════════════════════════════════════════════════════════
  {
    id: 'phase-1',
    title: 'Phase 1: Cases-Only Mode — Harness Without Source Code',
    goal: 'Support projects that provide only test cases (no source code, no docs). The harness pipeline should do pre-checks, fix semantic layer, LLM script building, and auto-heal — all from cases alone.',
    priority: 'critical',
    icon: <CloudServerOutlined />,
    color: '#ff4d4f',
    tasks: [
      {
        id: '1.1',
        date: TODAY,
        title: 'Cases-only pipeline entry point (--cases-only flag)',
        problem: 'The current pipeline requires source code (source_probe) and docs (semantic_builder from source). Projects that only provide cases cannot use the harness.',
        fix: 'Add --cases-only CLI flag. When set: skip source_probe + runtime_census (no source to scan). Use case descriptions as the ONLY input for semantic extraction. The case_generator stage becomes the entry point — it reads cases directly from a CSV/JSON file or DB.',
        verify: 'Run pipeline with --cases-only --project new_project_2 — no source code needed. Cases are read and processed.',
        files: 'run_pipeline.py, case_generator_v2.py',
        status: 'pending',
      },
      {
        id: '1.2',
        date: TODAY,
        title: 'Semantic layer inference from case descriptions alone',
        problem: 'Without source code, semantic_builder cannot extract intent_hints from source. But case descriptions contain enough NL to infer intents.',
        fix: 'In cases-only mode, semantic_builder uses LLM to extract intent_hints from case step descriptions (action + label + target_type). This is the same LLM that Standardize uses at runtime. Output: intent_hints.json + semantic_snapshot.json (with inferred css_prefix from runtime DOM probe if available, or a generic fallback).',
        verify: 'For a cases-only project, intent_hints.json is populated with inferred intents. semantic_snapshot.json has non-empty table.container and form.container (even if generic "table"/"form").',
        files: 'semantic_builder.py, intent_models.py',
        status: 'pending',
      },
      {
        id: '1.3',
        date: TODAY,
        title: 'Pre-check without source: DOM probe from running app',
        problem: 'Without source code, static_probe has nothing to scan. But if the app is running (localhost:5173), we can still do runtime DOM census.',
        fix: 'In cases-only mode, skip static_probe (Stage 1). If runtime_census credentials are available (HARNESS_LOGIN_USER/PASS), run runtime DOM census to get element_registry + css_prefix. If credentials are missing, use the new pre-run checklist file to prompt the operator.',
        verify: 'Cases-only project with running app + credentials: runtime_dom_inventory.json is produced. Without credentials: checklist file is shown.',
        files: 'run_pipeline.py (Stage 1-2 skip logic), census_probe.py',
        status: 'pending',
      },
      {
        id: '1.4',
        date: TODAY,
        title: 'LLM script builder for unknown frameworks',
        problem: 'Without source code, the harness cannot determine the frontend framework (React/Vue/Angular) or component library (antd/element/shadcn). Template generation uses framework-specific patterns.',
        fix: 'In cases-only mode, LLM script builder uses a generic Playwright script template (no framework assumptions). The template uses semantic_snapshot.css_prefix (from runtime DOM probe) to generate framework-aware selectors. If css_prefix is unknown, fall back to generic tag-based selectors (button, input, table).',
        verify: 'Cases-only project generates scripts that run on the app. Selectors use css_prefix when available, fall back to generic when not.',
        files: 'script_builder.py, generic_template.py.tpl (new)',
        status: 'pending',
      },
      {
        id: '1.5',
        date: TODAY,
        title: 'Scenario tagging on reports (cases-only vs full-source)',
        problem: 'Reports do not indicate whether the pipeline ran in cases-only or full-source mode. Developers cannot tell if the semantic layer was inferred (lower confidence) or extracted (higher confidence).',
        fix: 'Add a "scenario" field to pipeline_run_report.json: "full-source" | "cases-only" | "cases-only-with-runtime-census". Display the scenario as a Tag on the Home Report block + modal title.',
        verify: 'Home Report shows scenario tag. Cases-only runs are clearly distinguishable from full-source runs.',
        files: 'pipeline_run_report.py, PipelineRunReportBlock.tsx, PipelineRunReportModal.tsx',
        status: 'pending',
      },
    ],
  },

  // ════════════════════════════════════════════════════════════════════════
  // Phase 2: Harness ↔ Execution Timing & Capability Release
  // ════════════════════════════════════════════════════════════════════════
  {
    id: 'phase-2',
    title: 'Phase 2: Harness ↔ Execution Timing & Capability Release',
    goal: 'Release more harness capabilities at the right time. The harness should pre-fix semantic layer, script builder, and intent hints BEFORE execution. Runtime should consume harness fixes, not rediscover them.',
    priority: 'high',
    icon: <ThunderboltOutlined />,
    color: '#fa8c16',
    tasks: [
      {
        id: '2.1',
        date: TODAY,
        title: 'Harness-time semantic layer pre-fix (before execution)',
        problem: 'Currently the harness generates semantic_snapshot + intent_hints, but if they are wrong, the runtime discovers the failure during case execution (slow, expensive).',
        fix: 'The harness precheck stage (Stage 7.5) already runs cases in a browser. Extend it to collect DOM audit data and feed it back to semantic_builder. If precheck finds that a selector does not match (count=0), semantic_builder re-infers the intent_hint with the DOM audit as context. This is a harness-time "semantic pre-fix" loop.',
        verify: 'After precheck, semantic_snapshot.json has updated selectors that match the actual DOM. Runtime execution uses the fixed selectors (no runtime discovery needed).',
        files: 'run_pipeline.py (precheck → semantic_builder feedback loop), semantic_builder.py',
        status: 'pending',
      },
      {
        id: '2.2',
        date: TODAY,
        title: 'Harness-time script builder pre-fix (before execution)',
        problem: 'The harness generates scripts (dry_run), but if the script has a bug (e.g. wrong action routing, missing helper), the runtime discovers it during execution.',
        fix: 'The harness dry_run stage (Stage 6) already runs scripts in a browser. Extend it to collect Python tracebacks + audit_dom and feed them to auto_healer. If dry_run finds a routing_error, auto_healer uses executor_routing_knowledge to suggest a fix BEFORE the case goes to execution. The fix is applied to nl_tools_registry.py or the template, and the case is re-generated.',
        verify: 'After dry_run, cases that had routing errors are fixed. Runtime execution sees the fixed scripts (no routing failures).',
        files: 'run_pipeline.py (dry_run → auto_healer feedback loop), auto_healer.py',
        status: 'pending',
      },
      {
        id: '2.3',
        date: TODAY,
        title: 'Harness-time intent hint pre-fix (before execution)',
        problem: 'The harness standardizes steps and generates intent_hints, but if the LLM misroutes an action (e.g. select+menu_item → form_executor), the runtime discovers it during execution.',
        fix: 'The harness dry_run stage already runs scripts. Extend it to detect routing errors (using feedback_classifier Class 9). When detected, the harness applies the fix to nl_tools_registry.py _is_form_action and re-generates the affected cases. This is a harness-time "routing pre-fix" loop that prevents runtime routing failures.',
        verify: 'After dry_run, cases that had routing errors are re-generated with the correct routing. Runtime execution sees the correct intent_hints.',
        files: 'run_pipeline.py (dry_run → routing fix → re-generate loop), feedback_classifier.py, executor_routing_knowledge.py',
        status: 'pending',
      },
      {
        id: '2.4',
        date: TODAY,
        title: 'Runtime consumes harness fixes (no rediscovery)',
        problem: 'The runtime HealRouter + FailureAnalysisBLL have their own heuristic rules. They do not consult the harness fix knowledge base (fixed in B1/B2, but the feedback loop is one-way: harness → runtime).',
        fix: 'Establish a bidirectional feedback loop: (1) Harness → Runtime (already done via MCP endpoint + FailureAnalysisBLL enrichment). (2) Runtime → Harness: when runtime discovers a new failure pattern not in the harness knowledge base, it reports it back via a new MCP endpoint POST /api/diagnosis/report-new-pattern. The harness adds it to executor_routing_knowledge.py ROUTING_ERROR_PATTERNS on the next pipeline run.',
        verify: 'Runtime case with a new routing error pattern is reported back to the harness. Next pipeline run includes the new pattern in ROUTING_ERROR_PATTERNS.',
        files: 'HealRouter.cs (report new pattern), MCP endpoint (new), executor_routing_knowledge.py (auto-extend)',
        status: 'pending',
      },
      {
        id: '2.5',
        date: TODAY,
        title: 'Cases-only mode timing: when to run harness vs execution',
        problem: 'In cases-only mode, there is no source code to scan. The harness pipeline should be lighter (skip source_probe, skip static_probe) but still do semantic inference + precheck + dry_run + auto_heal. The timing question: should the harness run BEFORE execution, or can they run in parallel?',
        fix: 'Harness MUST run BEFORE execution (sequential, not parallel). The harness produces: (1) intent_hints.json (consumed by runtime Standardize), (2) semantic_snapshot.json (consumed by runtime executor), (3) generated_cases_v2.json (consumed by runtime case import), (4) precheck_results.json (consumed by runtime to skip known-failing cases). If any of these are missing, runtime falls back to LLM-only mode (slower, less stable). Document this timing dependency in the NewProjectOnline guide.',
        verify: 'NewProjectOnline guide has a "Harness ↔ Execution Timing" section explaining the dependency. Cases-only mode runs harness first, then execution.',
        files: 'NewProjectOnline.tsx (timing section), run_pipeline.py',
        status: 'pending',
      },
    ],
  },

  // ════════════════════════════════════════════════════════════════════════
  // Phase 3: Harness Pre-Run Checklist & Credentials
  // ════════════════════════════════════════════════════════════════════════
  {
    id: 'phase-3',
    title: 'Phase 3: Harness Pre-Run Checklist & Credentials',
    goal: 'Eliminate the "credentials_missing" skip that happens every run. Create a pre-run checklist file that the harness validates before starting.',
    priority: 'high',
    icon: <SafetyCertificateOutlined />,
    color: '#1890ff',
    tasks: [
      {
        id: '3.1',
        date: TODAY,
        title: 'Create harness pre-run checklist file (harness_prerun_checklist.json)',
        problem: 'runtime_census is skipped every run because HARNESS_LOGIN_USER/PASS env vars are not set. The operator does not know what prerequisites are needed until the pipeline fails.',
        fix: 'Create a config file at notes/{project}/harness_prerun_checklist.json that lists all prerequisites: (1) env vars (HARNESS_LOGIN_USER, HARNESS_LOGIN_PASS, HARNESS_SCRIPTS_DIR), (2) services (backend 5001, frontend 5173, MCP 8002), (3) Playwright installed, (4) DB connection string. The pipeline validates this file BEFORE Stage 1 and reports missing items as a structured checklist (not a buried log message).',
        verify: 'New project: harness_prerun_checklist.json is created from a template. Pipeline validates it and shows a clear checklist of what is missing.',
        files: 'run_pipeline.py (Stage 0: pre-run validation), harness_prerun_checklist.json (new template)',
        status: 'pending',
      },
      {
        id: '3.2',
        date: TODAY,
        title: 'Pre-run validation stage (Stage 0)',
        problem: 'The pipeline starts at Stage 1 (source_probe) with no pre-validation. Missing credentials/services are discovered mid-pipeline, wasting time.',
        fix: 'Add Stage 0 (pre_run_check) before Stage 1. Stage 0 validates: (1) all env vars in checklist are set, (2) all services are reachable (HTTP health check), (3) Playwright is installed, (4) DB connection works. Stage 0 produces a structured report: {item, status, detail}. Missing items are WARNING (non-blocking) but clearly visible in the Home Report.',
        verify: 'Pipeline Stage 0 runs before Stage 1. Missing items are shown in Home Report as a checklist.',
        files: 'run_pipeline.py (Stage 0), pipeline_run_report.py (new section)',
        status: 'pending',
      },
      {
        id: '3.3',
        date: TODAY,
        title: 'Checklist auto-generation for new projects',
        problem: 'A new project (e.g. new_project_2) has no harness_prerun_checklist.json. The operator does not know what to configure.',
        fix: 'When the pipeline runs for a new project (no checklist file found), it auto-generates one from a template with all items marked "TODO". The operator fills in the values and re-runs. The template includes: project URL, login credentials, DB connection string, service URLs, Playwright path.',
        verify: 'New project: pipeline auto-generates harness_prerun_checklist.json. Operator fills it in. Next run: Stage 0 validates all items.',
        files: 'run_pipeline.py (auto-generate checklist), templates/prerun_checklist.template.json (new)',
        status: 'pending',
      },
    ],
  },

  // ════════════════════════════════════════════════════════════════════════
  // Phase 4: Home Report Drill-Down for Harness-Internal Artifacts
  // ════════════════════════════════════════════════════════════════════════
  {
    id: 'phase-4',
    title: 'Phase 4: Home Report Drill-Down for Harness-Internal Artifacts',
    goal: 'Let developers click on any harness-internal artifact (ontology_gap_report.json, dry_run_report.json, failure_classification_report.json, etc.) and see its contents.',
    priority: 'high',
    icon: <FileSearchOutlined />,
    color: '#52c41a',
    tasks: [
      {
        id: '4.1',
        date: TODAY,
        title: 'MCP endpoint: GET /api/harness-artifact/read',
        problem: 'The Home Report shows 26 harness-internal artifacts (ontology_gap_report.json, search_inventory.json, supervision_report.json, dna_handshake_report.json, case_semantic_audit.json, dry_run_report.json, failure_classification_report.json, coverage_matrix.json, coverage_gap_report.json, rejected_cases.json) but developers cannot drill down to see their contents.',
        fix: 'Add MCP endpoint GET /api/harness-artifact/read?project={project}&artifact={artifact_name}. It reads notes/{project}/harness/{artifact_name} and returns the JSON content. Handles missing file (404) and large files (truncate to 50KB + note).',
        verify: 'GET /api/harness-artifact/read?project=testing_coworker&artifact=failure_classification_report.json returns the JSON content.',
        files: 'main.py (MCP endpoint), projectApi.ts (frontend API)',
        status: 'pending',
      },
      {
        id: '4.2',
        date: TODAY,
        title: 'Artifact drill-down modal in Home Report',
        problem: 'The consistency audit table shows artifact names but they are not clickable. Developers have to manually navigate to notes/{project}/harness/ to read the files.',
        fix: 'Make each artifact name in the consistency audit table clickable. Clicking opens a modal that shows the JSON content (pretty-printed, syntax-highlighted). Add a "Download" button for large files. Add a "Copy" button for sharing.',
        verify: 'Click on "failure_classification_report.json" in the consistency audit table → modal opens with JSON content.',
        files: 'PipelineRunReportModal.tsx (Section 6 consistency audit), ArtifactViewerModal.tsx (new component)',
        status: 'pending',
      },
      {
        id: '4.3',
        date: TODAY,
        title: 'Artifact summary cards (top-level view)',
        problem: 'Developers have to drill into each artifact to understand what it contains. There is no summary view.',
        fix: 'For key artifacts (dry_run_report, failure_classification_report, coverage_gap_report), show a summary card with the most important metrics: (1) dry_run_report: total cases, passed, failed, routing_errors. (2) failure_classification_report: A-E breakdown. (3) coverage_gap_report: total gaps, by category. These summary cards appear above the drill-down table.',
        verify: 'Home Report shows 3 summary cards for key artifacts. Click a card to drill into the full JSON.',
        files: 'PipelineRunReportModal.tsx (summary cards), PipelineRunReportBlock.tsx (compact summary)',
        status: 'pending',
      },
    ],
  },

  // ════════════════════════════════════════════════════════════════════════
  // Phase 5: Additional Improvements (3 Suggestions)
  // ════════════════════════════════════════════════════════════════════════
  {
    id: 'phase-5',
    title: 'Phase 5: Additional Improvements',
    goal: 'Three high-value improvements identified during the consistency audit.',
    priority: 'medium',
    icon: <ToolOutlined />,
    color: '#722ed1',
    tasks: [
      {
        id: '5.1',
        date: TODAY,
        title: 'Cluster fix dispatcher integration into pipeline (Phase 8B)',
        problem: 'cluster_fix_dispatcher.py exists but is NOT integrated into the pipeline. It produces cluster_fix_suggestions.json with Pareto-sorted fix targets, but the pipeline does not call it. auto_healer stubs (A/B/C/D) do not consult it.',
        fix: 'Add Stage 6.5 (cluster_fix_dispatch) between auto_heal (Stage 6g) and import_postprocess (Stage 7). Stage 6.5 calls cluster_fix_dispatcher to produce cluster_fix_suggestions.json. The report shows the top 5 fix targets by case-count impact. auto_healer stubs consult this file before applying fixes (per the docstring contracts added 2026-08-11).',
        verify: 'Pipeline Stage 6.5 produces cluster_fix_suggestions.json. Home Report shows top 5 fix targets. auto_healer docstrings reference cluster_fix_suggestions.json.',
        files: 'run_pipeline.py (Stage 6.5), cluster_fix_dispatcher.py, pipeline_run_report.py (new section)',
        status: 'pending',
      },
      {
        id: '5.2',
        date: TODAY,
        title: 'Wire real healer invocations (Phase 8C+ — replace stubs)',
        problem: 'auto_healer A/B/C(default)/D are stubs (healed=True, no real fix). The docstrings specify the invocation contract, but the real modules (case_generator_v2.regen, semantic_extender, locator_extender) are not wired.',
        fix: 'Wire the real healers one by one: (1) Class A: call case_generator_v2.regen_with_patched_desc. (2) Class B: call semantic_extender.extend (new module). (3) Class C default: call locator_extender.extend (new module). (4) Class D: call dry_run_engine.run_case with 2x timeout. Each healer replaces its stub body, keeps the HealResult contract, and sets healed=False on failure. Unit tests verify the real invocation.',
        verify: 'auto_healer no longer has "(stub — real invocation in later phase)" markers. All 4 classes have real implementations. Unit tests pass.',
        files: 'auto_healer.py (replace stubs), case_generator_v2.py, semantic_extender.py (new), locator_extender.py (new)',
        status: 'pending',
      },
      {
        id: '5.3',
        date: TODAY,
        title: 'Harness knowledge base auto-extend (runtime → harness feedback)',
        problem: 'When runtime discovers a new failure pattern not in executor_routing_knowledge.py, it is logged but not fed back to the harness. The knowledge base only grows when a developer manually adds patterns.',
        fix: 'Add a runtime → harness feedback mechanism: (1) Runtime HealRouter logs unknown patterns to a new DB table (RoutingPatternFeedback). (2) When the harness pipeline runs, it reads this table and auto-appends new patterns to ROUTING_ERROR_PATTERNS in executor_routing_knowledge.py. (3) The Home Report shows "X new patterns auto-added" in the failure classification section.',
        verify: 'Runtime case with a new routing error pattern → logged to RoutingPatternFeedback table. Next pipeline run → pattern auto-added to executor_routing_knowledge.py. Home Report shows the new pattern.',
        files: 'HealRouter.cs (log unknown patterns), RoutingPatternFeedbackEntity.cs (new), run_pipeline.py (auto-extend knowledge base), executor_routing_knowledge.py (auto-append)',
        status: 'pending',
      },
    ],
  },
];

const statusConfig = {
  pending: { color: 'default', icon: <ClockCircleOutlined />, text: 'Pending' },
  'in-progress': { color: 'processing', icon: <ClockCircleOutlined />, text: 'In Progress' },
  done: { color: 'success', icon: <CheckCircleOutlined />, text: 'Done' },
};

const priorityConfig = {
  critical: { color: '#ff4d4f', label: 'CRITICAL' },
  high: { color: '#fa8c16', label: 'HIGH' },
  medium: { color: '#1890ff', label: 'MEDIUM' },
};

function Todo() {
  const totalTasks = phases.reduce((sum, p) => sum + p.tasks.length, 0);
  const doneTasks = phases.reduce(
    (sum, p) => sum + p.tasks.filter((t) => t.status === 'done').length,
    0,
  );
  const overallPercent = Math.round((doneTasks / totalTasks) * 100);

  return (
    <div className={docStyles['docs-container']}>
      {/* Hero */}
      <div className={docStyles['docs-hero']}>
        <span className={docStyles['hero-badge']}>
          <i className="fas fa-tasks" style={{ marginRight: 6 }} />
          Maturity Roadmap
        </span>
        <h1>Implementation Maturity TODO</h1>
        <p className={docStyles['hero-desc']}>
          From full-source to cases-only: phased plan to release harness capabilities for projects
          without source code, fix semantic layer at harness time, and close the harness↔runtime
          consistency loop.
        </p>
      </div>

      {/* Scenario context */}
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 24, borderRadius: 12 }}
        message="Two project scenarios supported"
        description={
          <div style={{ fontSize: 13, lineHeight: 1.8 }}>
            <strong>Scenario A (full-source):</strong> Project provides source code + docs + cases.
            Harness does source_probe → semantic_builder → case_generator → precheck → dry_run →
            auto_heal → import. Semantic layer is extracted from source (high confidence).
            <br />
            <strong>Scenario B (cases-only):</strong> Project provides ONLY test cases (no source
            code, no docs). Harness skips source_probe + static_probe, uses LLM to infer semantic
            layer from case descriptions (medium confidence). If the app is running, runtime DOM
            census supplements the inferred semantic layer. This is the NEW scenario — Phase 1
            delivers it.
          </div>
        }
      />

      {/* Overall progress */}
      <div
        style={{
          background: '#fff',
          borderRadius: 12,
          padding: '24px 32px',
          marginBottom: 24,
          boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <Typography.Title level={4} style={{ margin: 0 }}>
            Overall Progress
          </Typography.Title>
          <Typography.Text type="secondary">
            {doneTasks} / {totalTasks} tasks completed
          </Typography.Text>
        </div>
        <Progress percent={overallPercent} status="active" strokeColor={{ from: '#1890ff', to: '#52c41a' }} />
      </div>

      {/* Phases */}
      {phases.map((phase) => {
        const phaseDone = phase.tasks.filter((t) => t.status === 'done').length;
        const phasePercent = Math.round((phaseDone / phase.tasks.length) * 100);
        const prio = priorityConfig[phase.priority];

        return (
          <div
            key={phase.id}
            style={{
              background: '#fff',
              borderRadius: 12,
              padding: '24px 32px',
              marginBottom: 24,
              boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
              borderLeft: `4px solid ${phase.color}`,
            }}
          >
            {/* Phase header */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 }}>
              <div
                style={{
                  width: 40,
                  height: 40,
                  borderRadius: 10,
                  background: `${phase.color}15`,
                  color: phase.color,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontSize: 20,
                }}
              >
                {phase.icon}
              </div>
              <div style={{ flex: 1 }}>
                <Typography.Title level={4} style={{ margin: 0 }}>
                  {phase.title}
                </Typography.Title>
                <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                  {phase.goal}
                </Typography.Text>
              </div>
              <Tag color={prio.color} style={{ margin: 0, fontWeight: 600 }}>
                {prio.label}
              </Tag>
            </div>

            {/* Phase progress */}
            <div style={{ margin: '12px 0 20px' }}>
              <Progress
                percent={phasePercent}
                size="small"
                strokeColor={phase.color}
                format={() => `${phaseDone}/${phase.tasks.length}`}
              />
            </div>

            {/* Tasks */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              {phase.tasks.map((task) => {
                const st = statusConfig[task.status];
                return (
                  <div
                    key={task.id}
                    style={{
                      border: '1px solid #f0f0f0',
                      borderRadius: 8,
                      padding: 16,
                      background: task.status === 'done' ? '#f6ffed' : '#fafafa',
                    }}
                  >
                    {/* Task header */}
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
                      <Typography.Text strong style={{ fontSize: 15 }}>
                        <span
                          style={{
                            display: 'inline-block',
                            background: '#1890ff',
                            color: '#fff',
                            borderRadius: 4,
                            padding: '2px 8px',
                            fontSize: 12,
                            marginRight: 8,
                          }}
                        >
                          {task.id}
                        </span>
                        {task.title}
                      </Typography.Text>
                      <Tag style={{ margin: '0 0 0 8px', fontSize: 11 }}>{task.date}</Tag>
                      <Tag color={st.color} icon={st.icon} style={{ marginLeft: 'auto' }}>
                        {st.text}
                      </Tag>
                    </div>

                    {/* Task body */}
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px 24px', fontSize: 13 }}>
                      <div>
                        <Typography.Text type="secondary" strong>
                          Problem:
                        </Typography.Text>
                        <div style={{ color: '#ff4d4f', marginTop: 4 }}>{task.problem}</div>
                      </div>
                      <div>
                        <Typography.Text type="secondary" strong>
                          Fix:
                        </Typography.Text>
                        <div style={{ color: '#52c41a', marginTop: 4 }}>{task.fix}</div>
                      </div>
                      <div>
                        <Typography.Text type="secondary" strong>
                          Verify:
                        </Typography.Text>
                        <div style={{ marginTop: 4 }}>{task.verify}</div>
                      </div>
                      <div>
                        <Typography.Text type="secondary" strong>
                          Files:
                        </Typography.Text>
                        <div style={{ marginTop: 4 }}>
                          <Tooltip title={task.files}>
                            <code
                              style={{
                                background: '#f5f5f5',
                                padding: '2px 6px',
                                borderRadius: 4,
                                fontSize: 12,
                                wordBreak: 'break-all',
                              }}
                            >
                              {task.files}
                            </code>
                          </Tooltip>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}

      {/* Timing dependency diagram */}
      <div
        style={{
          background: '#fff',
          borderRadius: 12,
          padding: '24px 32px',
          marginBottom: 24,
          boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
          borderLeft: '4px solid #1677ff',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16 }}>
          <div
            style={{
              width: 40,
              height: 40,
              borderRadius: 10,
              background: '#1677ff15',
              color: '#1677ff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 20,
            }}
          >
            <ApiOutlined />
          </div>
          <div>
            <Typography.Title level={4} style={{ margin: 0 }}>
              Harness ↔ Execution Timing Dependency
            </Typography.Title>
            <Typography.Text type="secondary" style={{ fontSize: 13 }}>
              The harness MUST run BEFORE execution. Runtime consumes harness outputs — not the
              other way around.
            </Typography.Text>
          </div>
        </div>

        <div
          style={{
            background: '#fafafa',
            borderRadius: 8,
            padding: 16,
            fontSize: 13,
            lineHeight: 1.8,
          }}
        >
          <Typography.Text strong style={{ color: '#1677ff' }}>
            Phase 1: Harness Pipeline (before execution)
          </Typography.Text>
          <ol style={{ margin: '8px 0 16px 20px', padding: 0 }}>
            <li>
              <strong>Stage 0:</strong> Pre-run checklist validation (credentials, services,
              Playwright) — <em>NEW</em>
            </li>
            <li>
              <strong>Stage 1:</strong> Source probe (skip in cases-only mode)
            </li>
            <li>
              <strong>Stage 2:</strong> Runtime DOM census (needs credentials — skip if missing)
            </li>
            <li>
              <strong>Stage 3-4:</strong> Semantic builder + finalize (infer from cases if no
              source)
            </li>
            <li>
              <strong>Stage 5:</strong> Case generator (LLM generates cases from semantic layer)
            </li>
            <li>
              <strong>Stage 6:</strong> Validation + dry_run + auto_heal (pre-fix semantic layer,
              scripts, routing — <em>NEW feedback loop</em>)
            </li>
            <li>
              <strong>Stage 6.5:</strong> Cluster fix dispatch (Pareto-sorted fix targets —{' '}
              <em>NEW</em>)
            </li>
            <li>
              <strong>Stage 7:</strong> Import postprocess (DB upsert + executor_extender)
            </li>
          </ol>

          <Typography.Text strong style={{ color: '#52c41a' }}>
            Phase 2: Runtime Execution (after harness)
          </Typography.Text>
          <ol style={{ margin: '8px 0 0 20px', padding: 0 }}>
            <li>
              Runtime reads <code>intent_hints.json</code> (from harness Stage 3-4)
            </li>
            <li>
              Runtime reads <code>semantic_snapshot.json</code> (from harness Stage 3-4)
            </li>
            <li>
              Runtime reads <code>generated_cases_v2.json</code> (from harness Stage 5)
            </li>
            <li>
              Runtime reads <code>precheck_results.json</code> (from harness Stage 7.5 — skip
              known-failing cases)
            </li>
            <li>
              Runtime HealRouter consults <code>executor_routing_knowledge.py</code> via MCP
              endpoint (from harness knowledge base)
            </li>
            <li>
              Runtime FailureAnalysisBLL reads{' '}
              <code>failure_classification_report.json</code> (from harness Stage 6)
            </li>
          </ol>
        </div>
      </div>

      {/* Footer note */}
      <div
        style={{
          background: '#fffbe6',
          border: '1px solid #ffe58f',
          borderRadius: 8,
          padding: '16px 24px',
          marginTop: 8,
        }}
      >
        <Typography.Text strong>
          <i className="fas fa-lightbulb" style={{ color: '#faad14', marginRight: 8 }} />
          Guideline
        </Typography.Text>
        <Typography.Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
          Phase 1 (cases-only mode) is the <strong>highest-impact</strong> change — it unlocks the
          harness for projects without source code. Phase 2 (timing) ensures harness fixes flow to
          runtime. Phase 3 (checklist) eliminates the credentials_missing skip. Phase 4
          (drill-down) makes harness-internal artifacts visible. Phase 5 (additional improvements)
          completes the fix system. All dates are 2026-08-11 (planning date).
        </Typography.Paragraph>
      </div>
    </div>
  );
}

export default Todo;
