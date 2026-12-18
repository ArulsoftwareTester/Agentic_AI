import axiosInstance from './axiosInstance';
import type { Response } from '@/types/api';
// Re-export the enums from ProjectHostTypes so consumers can compare step
// status / responsibility / wave / sign-off decision in a type-safe way.
// The backend returns string labels (PascalCase DTOs) which we match against
// these enum values.
export {
  WaveStage,
  StepStatus,
  StepResponsibility,
  ProjectHostStatus,
  SignOffDecision,
} from '@/pages/ProjectHost/ProjectHostTypes';

// ---------------------------------------------------------------------------
// Backend response DTOs (PascalCase — match ProjectHostDtos.cs exactly).
// The backend returns these wrapped in TData<T> (Tag / Message / Data).
// ---------------------------------------------------------------------------

/** GET /api/projecthost list item. Matches ProjectHostSummaryDto. */
export interface ProjectHostSummary {
  ProjectId: string;
  Name: string;
  /** Wave stage label, e.g. "Wave 1", "Post-Wave". */
  CurrentWave: string;
  OverallProgress: number; // 0-100
  /** Project status label, e.g. "PENDING", "ACTIVE", "LONG_TERM_SEDIMENTATION", "NEEDS_REMEDIATION". */
  Status: string;
  CasesTotal: number;
  CasesGenerated: number;
  CasesExecuted: number;
  PassRate: number; // 0-100
  CoverageRate: number; // 0-100
}

/** Single step in the detail response. Matches ProjectHostStepDto. */
export interface ProjectHostStep {
  StepId: string;
  /** Wave label, e.g. "Wave 1". */
  Wave: string;
  Name: string;
  /** Responsibility label: "AI" / "TC" / "PO" / "Human". */
  Responsibility: string;
  /** Status label: "PENDING" / "IN_PROGRESS" / "COMPLETED" / "BLOCKED". */
  Status: string;
  Inputs: string[];
  Outputs: string[];
  Blockers: string[];
  StartedAt: string | null;
  CompletedAt: string | null;
  /** MVP+1: real-time progress 0-100 (null when PENDING or COMPLETED). */
  ProgressPercent: number | null;
  /** MVP+1: human-readable progress message. */
  ProgressMessage: string | null;
}

/** GET /api/projecthost/{projectId} response. Matches ProjectHostDetailDto. */
export interface ProjectHostDetail {
  Project: ProjectHostSummary;
  GoalAProgress: number; // 0-100
  GoalBProgress: number; // 0-100
  GoalCProgress: number; // 0-100
  /** PO sign-off decision: "APPROVED" / "NEEDS_REVISION" / "REJECTED" / null. */
  SignOffDecision: string | null;
  Steps: ProjectHostStep[];
}

// ---------------------------------------------------------------------------
// Request body types
// ---------------------------------------------------------------------------

export interface CreateProjectHostRequest {
  Name: string;
  CasesTotal?: number;
}

export interface SubmitAIOutputRequest {
  StepId: string;
  /** Raw AI output JSON string for backend to validate against spec Section 4 schema. */
  AIOutputJson: string;
}

export interface SignOffRequest {
  /** "APPROVED" | "NEEDS_REVISION" | "REJECTED" */
  Decision: string;
  /** Required when REJECTED. */
  RemediationPlan?: string;
  /** Optional when NEEDS_REVISION. */
  RevisionNotes?: string;
}

// ---------------------------------------------------------------------------
// MVP+1: Real-time progress polling types
// ---------------------------------------------------------------------------

/** GET /api/projecthost/{projectId}/step/{stepId}/status response. Matches ProjectHostStepStatusDto. */
export interface ProjectHostStepStatus {
  StepId: string;
  /** Status label: "PENDING" / "IN_PROGRESS" / "COMPLETED" / "BLOCKED". */
  Status: string;
  /** Progress 0-100 (null when PENDING or COMPLETED). */
  ProgressPercent: number | null;
  /** Human-readable progress message. */
  ProgressMessage: string | null;
  StartedAt: string | null;
  CompletedAt: string | null;
  Blockers: string[];
}

/** POST /api/projecthost/{projectId}/step/{stepId}/progress request body. Matches UpdateStepProgressRequestDto. */
export interface UpdateStepProgressRequest {
  /** Progress 0-100. Undefined/null clears the progress. */
  ProgressPercent?: number | null;
  /** Optional human-readable message. */
  ProgressMessage?: string;
}

// ---------------------------------------------------------------------------
// API methods — follow the same pattern as capabilityGap.ts / capabilityLearned.ts:
//   const { data } = await axiosInstance.get/post(...);
//   return data;
// The returned `data` is the TData<T> wrapper ({ Tag, Message, Data }).
// ---------------------------------------------------------------------------

/** GET /api/projecthost — list all AI Native projects (oldest first). */
export const getProjectHostList = async () => {
  const { data } = await axiosInstance.get('api/projecthost');
  return data;
};

/** GET /api/projecthost/{projectId} — project detail with all 6 steps + goal progress. */
export const getProjectHostDetail = async (projectId: string | number) => {
  const { data } = await axiosInstance.get(`api/projecthost/${projectId}`);
  return data;
};

/** POST /api/projecthost — create a new AI Native project (creates project + 6 default PENDING steps). */
export const createProjectHost = async (name: string, casesTotal?: number) => {
  const body: CreateProjectHostRequest = { Name: name, ...(casesTotal !== undefined ? { CasesTotal: casesTotal } : {}) };
  const { data } = await axiosInstance.post('api/projecthost', body);
  return data;
};

/** POST /api/projecthost/{projectId}/ai-output — submit AI output JSON for a step. */
export const submitAIOutput = async (projectId: string | number, stepId: string, aiOutputJson: string) => {
  const body: SubmitAIOutputRequest = { StepId: stepId, AIOutputJson: aiOutputJson };
  const { data } = await axiosInstance.post(`api/projecthost/${projectId}/ai-output`, body);
  return data;
};

/** POST /api/projecthost/{projectId}/step/{stepId}/start — trigger TC execution for a step. */
export const startExecution = async (projectId: string | number, stepId: string) => {
  const { data } = await axiosInstance.post(`api/projecthost/${projectId}/step/${stepId}/start`);
  return data;
};

/**
 * MVP+1: GET /api/projecthost/{projectId}/step/{stepId}/status — poll step status + progress.
 * Frontend polls this every few seconds while step is IN_PROGRESS to render a progress bar.
 */
export const getStepStatus = async (projectId: string | number, stepId: string) => {
  const { data } = await axiosInstance.get(`api/projecthost/${projectId}/step/${stepId}/status`);
  return data;
};

/**
 * MVP+1: POST /api/projecthost/{projectId}/step/{stepId}/progress — update step progress.
 * Called by TC executor (Wave 2 probe / Wave 5 case run) as it works through the task.
 */
export const updateStepProgress = async (
  projectId: string | number,
  stepId: string,
  progressPercent: number | null,
  progressMessage?: string,
) => {
  const body: UpdateStepProgressRequest = {
    ...(progressPercent !== undefined ? { ProgressPercent: progressPercent } : {}),
    ...(progressMessage !== undefined ? { ProgressMessage: progressMessage } : {}),
  };
  const { data } = await axiosInstance.post(
    `api/projecthost/${projectId}/step/${stepId}/progress`,
    body,
  );
  return data;
};

/** POST /api/projecthost/{projectId}/signoff — PO sign-off (APPROVED / NEEDS_REVISION / REJECTED). */
export const signOff = async (
  projectId: string | number,
  decision: string,
  remediationPlan?: string,
  revisionNotes?: string,
) => {
  const body: SignOffRequest = {
    Decision: decision,
    ...(remediationPlan !== undefined ? { RemediationPlan: remediationPlan } : {}),
    ...(revisionNotes !== undefined ? { RevisionNotes: revisionNotes } : {}),
  };
  const { data } = await axiosInstance.post(`api/projecthost/${projectId}/signoff`, body);
  return data;
};

// ---------------------------------------------------------------------------
// Convenience: typed response wrappers (use when caller wants the full TData envelope).
// ---------------------------------------------------------------------------

export type ProjectHostListResponse = Response<ProjectHostSummary[]>;
export type ProjectHostDetailResponse = Response<ProjectHostDetail>;
export type ProjectHostActionResponse = Response<boolean>;
export type ProjectHostStepStatusResponse = Response<ProjectHostStepStatus>;
