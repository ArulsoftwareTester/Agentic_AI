/**
 * Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 6 SubTask 6.5)
 *
 * Frontend service layer for the harness incremental entry points + IntentHint
 * persistence + diagnostic closed-loop APIs. Used by:
 *   - TestSuite.tsx  → "Harness Suite" dropdown, "Re-probe Source", per-case
 *                       "Diagnostic Report" + "Harness This Case" icon buttons
 *   - TestCaseToolbar.tsx → "Edit IntentHint", "Edit Steps", "Re-harness This
 *                       Case", "Diagnostic Report", "Allow LLM Fallback" toggle
 *   - HarnessConsole.tsx → "Batch Re-standardize", "Batch Re-resolve",
 *                       "Re-probe Source", "Batch Dry-run Validate"
 *
 * Backend endpoints (verified against HarnessController.cs / TestCaseController.cs):
 *   POST /api/Harness/RunSuite   — body: SuiteHarnessParams
 *   POST /api/Harness/RunCase    — body: CaseHarnessParams
 *   POST /api/Harness/RunStage   — body: StageHarnessParams
 *   POST /api/Harness/ReProbe    — body: ReProbeHarnessParams
 *   GET  /api/Harness/Status/{runId}?fromIndex=N — poll progress (jobId)
 *   GET  /TestCase/GetIntentHints?caseId=...
 *   POST /TestCase/UpdateIntentHints?caseId=...  — body: UpdateIntentHintsRequest
 *   POST /TestCase/SetLlmFallbackEligible?caseId=...  — body: SetLlmFallbackEligibleRequest
 *
 * All four harness endpoints return { jobId, status: "running" } immediately;
 * the pipeline runs in the background. Callers poll getHarnessJobStatus(jobId)
 * to render a progress bar.
 */
import axios from 'axios';
import axiosInstance from './axiosInstance';
import { enqueueAllForProject } from './projectApi';

// ─── Strategy enum (mirrors backend SuiteHarnessParams.Strategy) ─────────
// Task 15.5 added 'standardize_resolver_only' for runtime delegation
// (standardize + resolver only, skip scenario_coverage_check).
export type HarnessSuiteStrategy =
  | 'harness_suite'
  | 'reprobe_source'
  | 'reprecheck'
  | 'full_reharness'
  | 'standardize_resolver_only';

// ─── Request param shapes (mirror backend HarnessBLL.cs DTOs) ────────────
export interface RunSuiteParams {
  suiteId: number | string;
  /** Stage-selection strategy. Defaults to "harness_suite" (standardize + resolver). */
  strategy?: HarnessSuiteStrategy;
  /** Filter by case run status: "failed" / "passed" / "not_run". */
  caseStatus?: 'failed' | 'passed' | 'not_run';
  /** Filter by LlmFallbackEligible flag. */
  llmEligible?: boolean;
  /** Re-harness cases whose IntentHintObtainedAt is before this ISO timestamp. */
  staleBefore?: string;
  /** Substring match on Tag or Module. */
  tag?: string;
  /** Task 15.6: when true, only re-harness cases whose BaseModifyTime >
   *  IntentHintObtainedAt (case was edited after last standardize) OR
   *  IntentHintObtainedAt is null (never harnessed). Fresh cases are skipped
   *  to avoid redundant standardize work during incremental runs. */
  staleOnly?: boolean;
  /** P-Fix-BatchStandardize-Scope: restrict the run to these case ids.
   *  FORWARD-COMPAT ONLY — the backend SuiteHarnessParams does NOT honor
   *  CaseIds yet (unknown JSON props are ignored, so behavior is unchanged
   *  whole-suite). Sent so the site "standardize checked rows" flow works
   *  the moment the backend filter lands. */
  caseIds?: string[];
}

export interface RunCaseParams {
  caseId: number | string;
  /** Comma-separated sub-stages: "standardize", "resolver",
   *  "standardize,resolver", "standardize,resolver,precheck".
   *  P2 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): the "precheck"
   *  token maps to the --include-precheck flag (browser replay; verdicts
   *  written back to DB via POST /TestCase/UpdatePrecheckResults — P0-3).
   *  Null/empty = default chain (standardize + resolver +
   *  scenario_coverage_check + quality_gate, no browser). */
  stages?: string;
}

export interface RunStageParams {
  projectId: number | string;
  /** Single stage: "standardize" / "resolver" / "quality_gate". */
  stage: 'standardize' | 'resolver' | 'quality_gate';
}

export interface ReProbeParams {
  projectId: number | string;
}

// ─── Response shapes ─────────────────────────────────────────────────────
export interface HarnessJobStartResult {
  jobId: string;
  status: string;
}

// Reuse the existing HarnessStatusResult shape (defined in projectApi.ts).
// We import the type indirectly via axios response to avoid a circular dep.
export interface HarnessJobStatus {
  RunId: string;
  Status: string; // running | success | failed | cancelled | not_found
  CurrentStage?: string;
  StartedAt?: string;
  FinishedAt?: string;
  Error?: string;
  ExitCode?: number;
  TotalLogLines: number;
  /** Incremental log lines — only returned for the slice after fromIndex. */
  Logs?: HarnessJobLogLine[];
  /** Index the client should pass as fromIndex on the next poll. */
  NextFromIndex?: number;
}

/** One streamed log line from GET /api/Harness/Status (mirrors HarnessLogLine). */
export interface HarnessJobLogLine {
  Ts?: string;
  Stream?: string; // stdout / stderr / stage / error
  Text: string;
}

// ─── IntentHint persistence (Task 7) ─────────────────────────────────────
/** One per-step IntentHint entry. Mirrors backend IntentHintEntry (OrchestratorModels.cs).
 *
 * Field naming: PascalCase for top-level fields (StepNo, Action, Target,
 * LlmFallbackEligible, Source) — matches C# DefaultContractResolver output
 * and MCP import_pre_sediment.py's PascalCase JSON keys.
 *
 * Target is a raw JObject containing the full intent_hint dict (not just the
 * Target sub-object). It may be in nested format (target.type,
 * target.semantic_locator.label) or flat format (target_type, label).
 * Use extractTargetType/extractLabel helpers in TestCaseHarnessBar to read
 * both shapes — mirrors C# IntentHintParser.Parse fallback chain. */
export interface IntentHintEntry {
  StepNo: number;
  Action: string;
  Target?: {
    // Nested shape: target.{type, semantic_locator.label, ...}
    target?: {
      type?: string;
      semantic_locator?: {
        label?: string;
        context?: string;
        [k: string]: unknown;
      };
      resolved_menu_path?: string;
      resolved_url?: string;
      [k: string]: unknown;
    };
    // Flat shape: target_type, label at root
    target_type?: string;
    label?: string;
    // DNA-injected steps (Source=harness_dna): locate via dna_id instead of type/label
    dna_id?: string;
    dna_params?: {
      project_name?: string;
      project_id?: string;
      [k: string]: unknown;
    };
    [k: string]: unknown;
  };
  LlmFallbackEligible?: boolean;
  Source?: string; // harness_standardize | harness_resolver | manual_edit | recording | harness_dna
  [k: string]: unknown;
}

export interface UpdateIntentHintsBody {
  /** Pre-serialized IntentHintEntry[] JSON. NULL allowed for clearing. */
  intentHints: string;
  /** ISO 8601 timestamp. If null, server uses UtcNow. */
  obtainedAtIso?: string;
  /** Source label. Defaults to "harness_standardize". */
  source?: string;
}

export interface SetLlmFallbackEligibleBody {
  eligible: boolean;
}

// ─── Diagnostic report (Task 2 — FailureAnalysisBLL.GetAiSuggestionAsync) ─
// Reuses the existing /TestCaseRunResult/GetAiSuggestion endpoint exposed in
// projectApi.ts as getAiSuggestion. The diagnostic report is also persisted
// to TestCaseRunResultEntity.DiagnosticReport (JSON shape below) by the
// DiagnosticWorker background service.

/**
 * Decode-first failure triage (skill batch-run-failure-triage, P-Skill-
 * AutoTrigger 2026-09-03). Auto-attached by GetAiSuggestionAsync for every
 * failed case — decodes the base64 TestScript, cross-checks the failed
 * step's IntentHint label and ranks root-cause hypotheses.
 */
export interface FailureTriage {
  decode_ok?: boolean;
  category?: string;
  failed_step_no?: number;
  action_text?: string;
  failure_excerpt?: string;
  hint_missing?: boolean;
  label_mismatch?: boolean;
  intent_hint?: {
    step_no?: number;
    action?: string;
    label?: string;
    recorded_locator?: string;
    container_anchor?: string;
  } | null;
  root_cause_hypotheses?: string[];
  triaged_at?: string;
}

export interface DiagnosticReport {
  what_failed?: string;
  why_it_failed?: string;
  quick_fix?: string;
  timeline?: Array<{ step?: number; event?: string; timestamp?: string }>;
  dom_audit_summary?: string;
  /** Decode-first triage — automatic, evidence-backed root-cause hypotheses. */
  triage?: FailureTriage | null;
  [k: string]: unknown;
}

// ─── API methods ─────────────────────────────────────────────────────────

/**
 * POST /api/Harness/RunSuite — run harness on a suite's cases.
 * Returns { jobId, status: "running" } immediately; pipeline runs in background.
 * Frontend polls getHarnessJobStatus(jobId) for progress.
 */
export const runSuite = async (params: RunSuiteParams): Promise<HarnessJobStartResult> => {
  const body = {
    SuiteId: params.suiteId,
    Strategy: params.strategy ?? 'harness_suite',
    CaseStatus: params.caseStatus,
    LlmEligible: params.llmEligible,
    StaleBefore: params.staleBefore,
    Tag: params.tag,
    StaleOnly: params.staleOnly ?? false,
    CaseIds: params.caseIds,
  };
  const res = await axiosInstance.post('/api/Harness/RunSuite', body);
  // Backend returns Ok(new { jobId, status = "running" }) — unwrapped by axios
  // interceptor (no Tag envelope). Defensive: support both shapes.
  const data = res.data?.Data ?? res.data;
  return data as HarnessJobStartResult;
};

/**
 * POST /api/Harness/RunCase — run harness on a single case.
 * stages = "standardize" | "resolver" | "standardize,resolver" | null/"" (default).
 */
export const runCase = async (params: RunCaseParams): Promise<HarnessJobStartResult> => {
  const body = {
    CaseId: params.caseId,
    Stages: params.stages ?? '',
  };
  const res = await axiosInstance.post('/api/Harness/RunCase', body, { silent: true } as any);
  const data = res.data?.Data ?? res.data;
  return {
    jobId: extractHarnessJobId(data),
    status: String(data?.status ?? data?.Status ?? ''),
  };
};

/** Read jobId from either camelCase (anonymous Ok) or PascalCase (DefaultContractResolver). */
export const extractHarnessJobId = (data: unknown): string => {
  if (!data || typeof data !== 'object') return '';
  const rec = data as Record<string, unknown>;
  const raw = rec.jobId ?? rec.JobId;
  return raw == null ? '' : String(raw).trim();
};

/**
 * POST /api/Harness/RunStage — run a single stage on all DB cases for a project.
 * stage = "standardize" | "resolver" | "quality_gate".
 */
export const runStage = async (params: RunStageParams): Promise<HarnessJobStartResult> => {
  const body = {
    ProjectId: params.projectId,
    Stage: params.stage,
  };
  const res = await axiosInstance.post('/api/Harness/RunStage', body);
  const data = res.data?.Data ?? res.data;
  return data as HarnessJobStartResult;
};

/**
 * POST /api/Harness/ReProbe — re-probe project source code
 * (source_probe + runtime_census only, skips stages 3-8). Does NOT regenerate cases.
 */
export const reProbe = async (params: ReProbeParams): Promise<HarnessJobStartResult> => {
  const body = {
    ProjectId: params.projectId,
  };
  const res = await axiosInstance.post('/api/Harness/ReProbe', body);
  const data = res.data?.Data ?? res.data;
  return data as HarnessJobStartResult;
};

/** Request for POST /api/Harness/RunDriftRecovery (UI Drift Recovery card, Suite page). */
export interface RunDriftRecoveryParams {
  projectId: string;
  /** Environment to run recovery against. Required by the backend contract. */
  environmentId: string;
}

/**
 * POST /api/Harness/RunDriftRecovery — one-click UI drift recovery for a project.
 * Body: { ProjectId, EnvironmentId }. Returns { jobId, status: "running" } —
 * same contract as runSuite; poll getHarnessJobStatus(jobId, fromIndex) for
 * progress. Log lines are prefixed "[DriftRecovery] ..." and the final
 * "[DriftRecovery] summary {...}" line carries per-case totals.
 */
export const runDriftRecovery = async (
  params: RunDriftRecoveryParams
): Promise<HarnessJobStartResult> => {
  const body = {
    ProjectId: params.projectId,
    EnvironmentId: params.environmentId,
  };
  const res = await axiosInstance.post('/api/Harness/RunDriftRecovery', body);
  // Backend returns Ok(new { jobId, status = "running" }) — unwrapped by axios
  // interceptor (no Tag envelope). Defensive: support both shapes.
  const data = res.data?.Data ?? res.data;
  return data as HarnessJobStartResult;
};

/**
 * GET /api/Harness/Status/{runId}?fromIndex=N — poll a harness pipeline run
 * (jobId returned by runSuite/runCase/runStage/reProbe). Use this to render
 * a progress bar in the UI.
 */
export const getHarnessJobStatus = async (
  runId: string,
  fromIndex = 0
): Promise<HarnessJobStatus> => {
  const res = await axiosInstance.get(`/api/Harness/Status/${runId}`, {
    params: { fromIndex },
    silent: true,
  } as any);
  const data = res.data?.Data ?? res.data;
  return data as HarnessJobStatus;
};

/**
 * GET /TestCase/GetIntentHints?caseId=... — read IntentHints JSON for a case.
 * Returns an empty array when the case exists but the IntentHints column is
 * NULL (legacy case not yet harnessed).
 */
export const getIntentHints = async (caseId: number | string): Promise<IntentHintEntry[]> => {
  const res = await axiosInstance.get('/TestCase/GetIntentHints', {
    params: { caseId },
    silent: true,
  } as any);
  const data = res.data?.Data ?? res.data;
  return (data ?? []) as IntentHintEntry[];
};

/**
 * POST /TestCase/UpdateIntentHints?caseId=... — harness writes IntentHints
 * JSON + timestamp + syncs case-level eligible flag. Used by the "Edit
 * IntentHint" modal save flow.
 */
export const updateIntentHints = async (
  caseId: number | string,
  body: UpdateIntentHintsBody
): Promise<number> => {
  const payload = {
    IntentHints: body.intentHints,
    ObtainedAtIso: body.obtainedAtIso,
    Source: body.source ?? 'manual_edit',
  };
  const res = await axiosInstance.post('/TestCase/UpdateIntentHints', payload, {
    params: { caseId },
  });
  const data = res.data?.Data ?? res.data;
  return typeof data === 'number' ? data : 0;
};

/**
 * POST /TestCase/SetLlmFallbackEligible?caseId=... — toggle the case-level
 * LLM fallback flag. Syncs per-step flags inside the IntentHints JSON.
 * Used by the "Allow LLM Fallback" checkbox in TestCaseToolbar.
 */
export const updateLlmEligible = async (
  caseId: number | string,
  eligible: boolean
): Promise<number> => {
  const res = await axiosInstance.post(
    '/TestCase/SetLlmFallbackEligible',
    { Eligible: eligible },
    { params: { caseId } }
  );
  const data = res.data?.Data ?? res.data;
  return typeof data === 'number' ? data : 0;
};

// ─── Versioned UI-drift triage (spec: versioned-baseline-drift-triage) ───

/** Query params for GET /TestCase/GetDriftVersionSummary. */
export interface DriftVersionSummaryParams {
  projectId: string;
  /** Baseline version to summarize (e.g. "v1.2"); omit for the latest. */
  version?: string;
}

/** Response of GET /TestCase/GetDriftVersionSummary — per-version drift
 * verdict counts for the Library stats block. */
export interface DriftVersionSummary {
  /** Cases referencing elements changed since the previous baseline version. */
  changed: number;
  /** Legacy mask-source verdicts (UiDriftStatus == "drifted") — surfaced as
   *  their own bucket so legacy recovery rows stay visible. */
  drifted: number;
  /** Checked cases whose referenced elements are unchanged in this version. */
  unchanged: number;
  /** Cases not yet checked (no step labels / pending precheck). */
  not_checked: number;
  /** Version-distortion guard: true when the probe found element-set
   *  differences while the FE package.json version was NOT bumped. */
  version_distortion: boolean;
  /** Version master (master-data revision): stable version code the counts
   *  were computed against, and the formal version name (empty when the
   *  master row has no display name yet). */
  versionCode?: string;
  versionName?: string;
}

/**
 * GET /TestCase/GetDriftVersionSummary?projectId=..&version=.. — per-version
 * changed/unchanged/not_checked counts + the version_distortion warning flag.
 */
export const getDriftVersionSummary = async (
  params: DriftVersionSummaryParams
): Promise<DriftVersionSummary> => {
  const res = await axiosInstance.get('/TestCase/GetDriftVersionSummary', {
    params: { projectId: params.projectId, version: params.version || undefined },
  });
  const data = res.data?.Data ?? res.data;
  return (data ?? {
    changed: 0,
    drifted: 0,
    unchanged: 0,
    not_checked: 0,
    version_distortion: false,
  }) as DriftVersionSummary;
};

/** Subset of the backend BatchEnqueueResult returned by EnqueueAllForProject. */
export interface BatchEnqueueResult {
  TotalEnqueued?: number;
  TotalFailed?: number;
  EnqueueMismatchReason?: string;
}

/**
 * Batch re-run for the Library "changed" set (spec: versioned-baseline-drift-
 * triage Task 4). Reuses the EXISTING POST /TestCase/EnqueueAllForProject
 * endpoint via the projectApi wrapper (single-orchestrator principle: this is
 * a light-weight enqueue-only shortcut — drift_recovery remains the only
 * closed-loop orchestrator doing triage/poll/report). Only the filtered
 * changed case ids are enqueued via TestCaseIds.
 */
export const rerunDriftChangedCases = async (params: {
  projectId: string;
  environmentId: string;
  testCaseIds: string[];
}): Promise<BatchEnqueueResult> => {
  const res = await enqueueAllForProject({
    ProjectId: params.projectId,
    EnvironmentId: params.environmentId,
    TestCaseIds: params.testCaseIds,
  });
  const data = (res as any)?.data ?? res;
  const batchResult = data?.Data ?? data?.data ?? {};
  return batchResult as BatchEnqueueResult;
};

// ─── Role-permission handling (spec: role-permission-handling-and-case-dualization, Task 5.3) ───

/**
 * TestCaseEntity.RoleHandleStatus values (Task 1.1):
 *   ''                — not handled (legacy rows)
 *   'role_wall'       — kept as the permission-wall negative case (RoleId backfilled
 *                       with the 403-causing role, empty-only)
 *   'role_privileged' — auto-generated privileged clone (evidence-backed minimal role)
 *   'needs_human'     — no/low source-code evidence, wall role backfilled only
 */
export type RoleHandleStatus = '' | 'role_wall' | 'role_privileged' | 'needs_human';

/**
 * Response of GET /TestCase/GetRoleHandleSummary?projectId=... — per-status
 * counts for the Library "Role Handling (N)" stats block and the Home
 * baseline-version card "Role Handling" tab.
 */
export interface RoleHandleSummary {
  /** Permission-wall negative cases (role_wall). */
  wall: number;
  /** Privileged clones (role_privileged). */
  privileged: number;
  /** Low-confidence cases requiring manual handling (needs_human). */
  needs_human: number;
  /** SECURITY finding: wall cases whose re-run produced a business-success
   *  signal — the permission wall no longer blocks (wall_broken). */
  wall_broken: number;
  /** Medium-confidence privileged cases awaiting manual confirmation
   *  (RoleHandleStatus='role_privileged' AND RoleHandleDetail empty or
   *  containing "pending" — same derivation as the backend list filter
   *  roleHandleStatus=pending). Always reported since the backend
   *  JsonProperty contract pin; subset of privileged (NOT additive). */
  pending?: number;
  /** Latest RoleHandledAt across handled cases (ISO 8601) — 最近处置时间. */
  lastHandledAt?: string | null;
}

/**
 * GET /TestCase/GetRoleHandleSummary?projectId=.. — wall/privileged/needs_human/
 * wall_broken counts + the latest handling timestamp. Missing fields default to 0
 * so the UI chips always render.
 */
export const getRoleHandleSummary = async (projectId: string): Promise<RoleHandleSummary> => {
  const res = await axiosInstance.get('/TestCase/GetRoleHandleSummary', {
    params: { projectId },
  });
  const data = res.data?.Data ?? res.data;
  return (data ?? { wall: 0, privileged: 0, needs_human: 0, wall_broken: 0 }) as RoleHandleSummary;
};

/**
 * POST /TestCase/UpdateRoleHandleStatus — batch write RoleHandleStatus (+detail)
 * for the given case ids. Backend Task 2.2 validates role names against the
 * AgentAccountSecret role domain and rejects invalid ones. Returns the number of
 * affected rows (0 when the response shape is unexpected).
 */
export const updateRoleHandleStatus = async (params: {
  caseIds: Array<number | string>;
  status: RoleHandleStatus;
  /** Optional RoleHandleDetail text (e.g. triage evidence "role=X; file:line"). */
  detail?: string;
}): Promise<number> => {
  const res = await axiosInstance.post('/TestCase/UpdateRoleHandleStatus', {
    CaseIds: params.caseIds,
    Status: params.status,
    Detail: params.detail,
  });
  const data = res.data?.Data ?? res.data;
  return typeof data === 'number' ? data : 0;
};

/**
 * POST /TestCase/ConfirmRoleHandle?caseId=.. — one-click confirmation of a
 * medium-confidence privileged case: sets RoleHandleDetail=confirmed and reuses
 * the existing enqueue mechanism so AutoJob picks the case up. Returns the
 * number of affected rows (0 when the response shape is unexpected).
 */
export const confirmRoleHandle = async (caseId: number | string): Promise<number> => {
  const res = await axiosInstance.post('/TestCase/ConfirmRoleHandle', null, {
    params: { caseId },
  });
  const data = res.data?.Data ?? res.data;
  return typeof data === 'number' ? data : 0;
};

// ─── Verdict annotations (spec: add-journey-e2e-cases-project-overview-verdict-taxonomy, Task 1 P1) ───

/**
 * Served by the MCP Starlette server on port 8002 at /api2/verdict-annotations
 * (read-only, unauthenticated — same pattern as /api2/helper-manifest, so it
 * does NOT go through the C# backend axiosInstance auth + Tag envelope).
 */
const VERDICT_MCP_BASE_URL =
  (import.meta.env.VITE_MCP_BASE_URL as string | undefined) || 'http://localhost:8002';

const verdictMcpAxios = axios.create({
  baseURL: VERDICT_MCP_BASE_URL,
  timeout: 30000,
});

/** One per-case verdict annotation from GET /api2/verdict-annotations. */
export interface CaseVerdictAnnotation {
  /** Ops verdict string, e.g. "ok_pass" / "wall_held" / "environment_blocked".
   *  null when not annotated (report missing / history mismatch / no run). */
  verdict: string | null;
  /** True ONLY for a genuine functional pass (ok_pass). null when not annotated. */
  is_functional_pass: boolean | null;
  /** DB history row id the annotation was joined against (null when never run). */
  history_id: number | string | null;
  /** False = 无注记 / no annotation — never fabricate a verdict. */
  annotated: boolean;
}

/** Response of GET /api2/verdict-annotations?project={slug}&project_id={numeric}. */
export interface VerdictAnnotationsResponse {
  status: 'ok' | 'partial';
  project_id: number | string | null;
  project: string | null;
  report_path: string | null;
  /** False → UI shows the "无注记 / no annotation" state. */
  report_found: boolean;
  report_generated_at?: string | null;
  join_summary: { matched: number; mismatched: number; missing: number };
  /** Keyed by caseId (string). */
  verdicts: Record<string, CaseVerdictAnnotation>;
  generated_at?: string;
  errors?: string[];
}

export interface VerdictAnnotationsParams {
  /** Numeric project id (from URL / localStorage). */
  projectId?: string | number;
  /** Project slug (e.g. "dealforce") — alternative to projectId. */
  project?: string;
}

/**
 * GET /api2/verdict-annotations — per-case verdict annotations joined from
 * the ops report ledger. The backend only annotates when the report's
 * history_id equals the DB latest run row's history_id (stale reports from
 * batch re-runs never annotate); missing report / mismatch → annotated:false.
 */
export const getVerdictAnnotations = async (
  params: VerdictAnnotationsParams
): Promise<VerdictAnnotationsResponse> => {
  const res = await verdictMcpAxios.get('/api2/verdict-annotations', {
    params: {
      project_id: params.projectId != null ? String(params.projectId) : undefined,
      project: params.project || undefined,
    },
    silent: true,
  } as any);
  const data = res.data ?? {};
  return {
    ...data,
    join_summary: data.join_summary ?? { matched: 0, mismatched: 0, missing: 0 },
    verdicts: data.verdicts ?? {},
  } as VerdictAnnotationsResponse;
};

// ─── Helpers (used by UI + tests) ────────────────────────────────────────

/**
 * Format an ISO timestamp as "Last harnessed: YYYY-MM-DD HH:mm" for display.
 * Returns "Not yet harnessed" when the input is null/empty/epoch.
 */
export const formatLastHarnessed = (isoTimestamp: string | null | undefined): string => {
  if (!isoTimestamp) return 'Not yet harnessed';
  // Avoid pulling dayjs at module load (test environment is node). Lazy import
  // would complicate tests; just use Date directly for this simple format.
  const d = new Date(isoTimestamp);
  if (isNaN(d.getTime())) return 'Not yet harnessed';
  // Reject the epoch sentinel (1970-01-01) used by some legacy rows.
  if (d.getUTCFullYear() === 1970) return 'Not yet harnessed';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `Last harnessed: ${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

/**
 * Pretty-print an IntentHintEntry[] for the read-only "IntentHint" panel.
 * Returns a 2-space-indented JSON string. Returns "[]" for empty input.
 */
export const formatIntentHintsJson = (entries: IntentHintEntry[] | null | undefined): string => {
  if (!entries || entries.length === 0) return '[]';
  try {
    return JSON.stringify(entries, null, 2);
  } catch {
    return '[]';
  }
};

const withoutSource = (entry: IntentHintEntry): string => {
  const { Source: _source, ...rest } = entry;
  return JSON.stringify(rest);
};

/**
 * Tag entries the user changed in the IntentHint JSON editor (or added) with
 * Source="manual_edit" so harness re-standardize keeps them instead of
 * overwriting them with regenerated hints. Unchanged entries keep their Source.
 */
export const markManualEditedIntentHints = (
  original: IntentHintEntry[] | null | undefined,
  edited: IntentHintEntry[],
): IntentHintEntry[] => {
  const originalByStep = new Map((original || []).map((e) => [e.StepNo, e]));
  return edited.map((entry) => {
    const before = originalByStep.get(entry.StepNo);
    if (before && withoutSource(before) === withoutSource(entry)) return entry;
    return { ...entry, Source: 'manual_edit' };
  });
};

/**
 * Parse a raw DiagnosticReport JSON string (stored on
 * TestCaseRunResultEntity.DiagnosticReport) into a structured object.
 * Returns null when the input is empty or unparseable.
 */
export const parseDiagnosticReport = (raw: string | null | undefined): DiagnosticReport | null => {
  if (!raw) return null;
  try {
    return JSON.parse(raw) as DiagnosticReport;
  } catch {
    return null;
  }
};

/**
 * Build a 5-item strategy menu for the "Harness Suite" dropdown.
 * Each item carries the backend strategy value + a human label + tooltip.
 *
 * Task 15.5 added 'standardize_resolver_only' for runtime delegation
 * (standardize + resolver only, skip scenario_coverage_check).
 *
 * P1 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): tooltips state the
 * EXACT stage chain each strategy triggers (must mirror HarnessBLL.
 * BuildSuiteCliArgs — single source of truth is that C# method; keep these
 * strings in sync when a chain changes). The default item is labeled
 * "(Batch Standardize)" so its primary action is obvious.
 */
export const HARNESS_SUITE_STRATEGY_ITEMS: Array<{
  key: HarnessSuiteStrategy;
  label: string;
  tooltip: string;
}> = [
  {
    key: 'harness_suite',
    label: 'Harness Suite (Batch Standardize)',
    tooltip:
      'Batch Standardize chain: ① standardize — LLM regenerates IntentHints (Action/Target/label) ' +
      'and persists them + TestStepComplete to DB; ② resolver — injects resolved_url / menu_path ' +
      'into menu steps (live-app navigation truth); ③ scenario coverage check — maps cases to ' +
      'CQ coverage. No case regeneration, no browser. Fast (~minutes).',
  },
  {
    key: 'standardize_resolver_only',
    label: 'Standardize + Resolver Only',
    tooltip:
      'Chain: standardize → resolver only (skips CQ coverage). For runtime delegation after a ' +
      'case edit; use the default strategy for the full no-browser chain.',
  },
  {
    key: 'reprobe_source',
    label: 'Re-probe Source',
    tooltip:
      'Chain: source_probe + runtime_census (re-scan project source, refresh element_registry ' +
      'with live_ui_overrides) → standardize → resolver. Use after pulling new FE source code.',
  },
  {
    key: 'reprecheck',
    label: 'Re-precheck After Edit',
    tooltip:
      'Chain: standardize → resolver → precheck (each case replayed in a real browser; ' +
      '~15s/case at concurrency 3). Results written back to DB: PrecheckResult / ' +
      'PrecheckFailedStep / PrecheckFailedReason, failed→passed cases auto-unblock.',
  },
  {
    key: 'full_reharness',
    label: 'Full Re-harness',
    tooltip:
      'DANGEROUS: all 8 stages — regenerates cases, overwrites existing ones. Only for major ' +
      'project changes.',
  },
];
