import type { ExecutionTraceItem, TestStep } from '@/types/suite';
import { decodeActualResult } from '@/utils/decodeActualResult';
import { normalizeCopilotCaseResults } from '@/utils/copilotCaseResults';

type CopilotTracePayload = {
  report_version?: number;
  event?: string;
  event_id?: string;
  event_seq?: number;
  step_no?: number | string;
  step_status?: string;
  step_text?: string;
  expectation?: string;
  reason?: string;
  actual_result?: string;
  action_receipts?: unknown[];
  screenshot_url?: string;
  case_steps?: Array<{ step_no?: number | string; step_text?: string; expectation?: string }>;
  case_status?: string;
  case_reason?: string;
};

export type CopilotReportStep = {
  stepNo: number;
  stepText: string;
  expectation: string;
  status: 'pending' | 'running' | 'passed' | 'failed' | 'blocked';
  actualResult: string;
  actionReceipts: unknown[];
  screenshotUrl?: string;
  testStep: TestStep;
};

export type CopilotRunReport = {
  hasSnapshot: boolean;
  steps: CopilotReportStep[];
  stepsDetail: TestStep[];
  activeStepNo: number | null;
  passedCount: number;
  completedCount: number;
  caseStatus?: string;
  caseReason?: string;
};

function parsePayload(trace: ExecutionTraceItem): CopilotTracePayload | null {
  if (trace?.Phase !== 'CopilotProgress' || !trace.OutputSnapshot) return null;
  try {
    return JSON.parse(trace.OutputSnapshot) as CopilotTracePayload;
  } catch {
    return null;
  }
}

function stepNumber(value: unknown): number | null {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function traceTime(trace: ExecutionTraceItem): number {
  const value = trace.EndTime || trace.StartTime || '';
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

/** Keep the authored snapshot and all verdicts even when the activity log is long. */
export function selectCopilotProgressTraces(
  traces: ExecutionTraceItem[] | null | undefined,
): ExecutionTraceItem[] {
  const parsed = (traces || [])
    .filter((trace) => trace?.Phase === 'CopilotProgress')
    .map((trace, index) => ({ trace, payload: parsePayload(trace), index }))
    .filter((item) => item.payload);

  const deduped = new Map<string, typeof parsed[number]>();
  for (const item of parsed) {
    const identity = item.payload?.event_id
      || `${item.payload?.event || 'event'}:${item.payload?.event_seq ?? item.index}:${item.payload?.step_no ?? ''}`;
    deduped.set(identity, item);
  }
  const ordered = Array.from(deduped.values()).sort((a, b) => {
    const seqA = Number(a.payload?.event_seq) || 0;
    const seqB = Number(b.payload?.event_seq) || 0;
    if (seqA && seqB && seqA !== seqB) return seqA - seqB;
    return traceTime(a.trace) - traceTime(b.trace) || a.index - b.index;
  });

  const caseEvents = ordered.filter(({ payload }) =>
    ['case_started', 'case_completed', 'case_interrupted', 'case_cancelled', 'case_invalid'].includes(payload?.event || ''),
  );
  const outcomeEvents = ordered.filter(({ payload }) => payload?.event === 'step_outcome');
  const latestStepStarts = new Map<number, typeof ordered[number]>();
  for (const item of ordered) {
    if (item.payload?.event !== 'step_started') continue;
    const no = stepNumber(item.payload.step_no);
    if (no != null) latestStepStarts.set(no, item);
  }
  const key = (item: typeof ordered[number]) => item.payload?.event_id
    || `${item.payload?.event || ''}:${item.payload?.event_seq ?? item.index}:${item.payload?.step_no ?? ''}`;
  const keep = new Map<string, typeof ordered[number]>();
  [...caseEvents, ...outcomeEvents, ...latestStepStarts.values(), ...ordered.slice(-100)].forEach((item) => keep.set(key(item), item));
  return Array.from(keep.values())
    .sort((a, b) => {
      const seqA = Number(a.payload?.event_seq) || 0;
      const seqB = Number(b.payload?.event_seq) || 0;
      if (seqA && seqB && seqA !== seqB) return seqA - seqB;
      return traceTime(a.trace) - traceTime(b.trace) || a.index - b.index;
    })
    .map(({ trace }) => trace);
}

function encodeJson(value: unknown): string {
  const bytes = new TextEncoder().encode(JSON.stringify(value));
  let binary = '';
  bytes.forEach((byte) => { binary += String.fromCharCode(byte); });
  return btoa(binary);
}

function normalizeOutcome(value: unknown): CopilotReportStep['status'] | null {
  const status = String(value || '').trim().toLowerCase();
  if (status === 'passed' || status === 'success') return 'passed';
  if (status === 'failed' || status === 'failure') return 'failed';
  if (status === 'blocked' || status === 'skipped' || status === 'not_attempted') return 'blocked';
  return null;
}

function toTestStep(row: Omit<CopilotReportStep, 'testStep'>): TestStep {
  const hasOutcome = ['passed', 'failed', 'blocked'].includes(row.status);
  const actual = row.actualResult || (row.status === 'passed'
    ? 'Copilot reported the step passed.'
    : row.status === 'running' ? '' : 'No Copilot result was reported for this step.');
  return {
    StepNo: row.stepNo,
    TestSteps: `${row.stepNo}. ${row.stepText}`,
    ExpectResult: row.expectation,
    ActualResult: hasOutcome ? encodeJson({
      status: row.status === 'blocked' ? 'skipped' : row.status,
      ...(row.status === 'passed' ? { verified: actual } : { error: actual }),
      execution_source: 'copilot_case',
      action_receipts: row.actionReceipts,
    }) : '',
    IsSuccess: row.status === 'passed',
    ScreenShortUrls: row.screenshotUrl ? [row.screenshotUrl] : [],
  };
}

/** Merge durable Copilot progress with final persisted rows, preferring final rows. */
export function buildCopilotRunReport(
  traces: ExecutionTraceItem[] | null | undefined,
  finalSteps: TestStep[] | null | undefined,
  finished = false,
): CopilotRunReport {
  const selected = selectCopilotProgressTraces(traces);
  const events = selected.map((trace) => ({ trace, payload: parsePayload(trace) })).filter((x) => x.payload);
  const snapshotEvent = events.find(({ payload }) => payload?.event === 'case_started'
    && Array.isArray(payload.case_steps));
  const caseSteps = (snapshotEvent?.payload?.case_steps || [])
    .map((step) => ({ ...step, stepNo: stepNumber(step.step_no) }))
    .filter((step): step is typeof step & { stepNo: number } => step.stepNo != null);

  const rows: CopilotReportStep[] = caseSteps.map((step) => ({
    stepNo: step.stepNo,
    stepText: String(step.step_text || ''),
    expectation: String(step.expectation || ''),
    status: 'pending',
    actualResult: '',
    actionReceipts: [],
  }));
  const byStepNo = new Map<number, CopilotReportStep>();
  rows.forEach((row) => { if (!byStepNo.has(row.stepNo)) byStepNo.set(row.stepNo, row); });
  let activeStepNo: number | null = null;
  let caseStatus: string | undefined;
  let caseReason: string | undefined;

  for (const { payload } of events) {
    const event = payload?.event || '';
    const no = stepNumber(payload?.step_no);
    const row = no == null ? undefined : byStepNo.get(no);
    if (event === 'step_started' && row && !['passed', 'failed', 'blocked'].includes(row.status)) {
      row.status = 'running';
      activeStepNo = no;
    } else if (event === 'step_outcome' && row) {
      row.status = normalizeOutcome(payload?.step_status) || 'failed';
      row.actualResult = String(payload?.actual_result || payload?.reason || 'Copilot reported a step outcome.');
      row.actionReceipts = Array.isArray(payload?.action_receipts) ? payload.action_receipts : [];
      row.screenshotUrl = payload?.screenshot_url;
      if (activeStepNo === no) activeStepNo = null;
    } else if ((event === 'case_interrupted' || event === 'case_cancelled' || event === 'case_invalid') && row) {
      row.status = 'blocked';
      row.actualResult = String(payload?.reason || 'Copilot stopped before reporting this step.');
    } else if (event === 'case_completed') {
      caseStatus = String(payload?.case_status || '');
      caseReason = String(payload?.reason || '');
      activeStepNo = null;
    }
  }

  const normalizedFinal = normalizeCopilotCaseResults(finalSteps);
  if (normalizedFinal.isCopilotCaseResult) {
    for (const finalStep of normalizedFinal.steps) {
      const no = stepNumber(finalStep.StepNo)
        ?? stepNumber((finalStep.TestSteps || '').match(/^\s*(\d+)[.:：)]/)?.[1]);
      if (no == null) continue;
      const row = byStepNo.get(no);
      if (!row) continue;
      const decoded = decodeActualResult(finalStep.ActualResult);
      row.status = normalizeOutcome(decoded.status) || (finalStep.IsSuccess ? 'passed' : 'failed');
      const verifiedResult = typeof decoded.verified === 'string'
        ? decoded.verified : decoded.verified?.verified;
      row.actualResult = decoded.errorMessage || verifiedResult || row.actualResult || 'Final Copilot result persisted.';
      const persistedScreenshot = finalStep.ScreenShortUrls?.[0] || finalStep.screenShortUrls?.[0];
      row.screenshotUrl = persistedScreenshot || row.screenshotUrl;
    }
  }

  if (finished) {
    rows.forEach((row) => {
      if (row.status === 'pending' || row.status === 'running') {
        row.status = 'blocked';
        row.actualResult = row.actualResult || 'The run ended before Copilot reported an outcome for this step.';
      }
    });
    activeStepNo = null;
  }

  const steps = rows.map((row) => ({ ...row, testStep: toTestStep(row) }));
  return {
    hasSnapshot: !!snapshotEvent && rows.length > 0,
    steps,
    stepsDetail: steps.map((row) => row.testStep),
    activeStepNo,
    passedCount: steps.filter((row) => row.status === 'passed').length,
    completedCount: steps.filter((row) => ['passed', 'failed', 'blocked'].includes(row.status)).length,
    caseStatus,
    caseReason,
  };
}
