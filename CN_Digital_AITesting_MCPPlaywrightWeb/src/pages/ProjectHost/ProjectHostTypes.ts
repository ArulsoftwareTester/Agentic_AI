// ProjectHost feature — TypeScript types
// Spec: rebuild-home-and-add-ai-native-project-host/spec.md
// Section 2.1 (ProjectHost) + 2.2 (ProjectHostStep) + 2.3 (Goals) + 4 (AIOutput schema)
//
// Naming conventions:
// - camelCase for ProjectHost / ProjectHostStep fields (TypeScript/frontend convention)
// - snake_case for AIOutput fields (matches Python emitter JSON exactly per spec Section 4)
// - enum for finite sets, interface for object shapes, Record<string, unknown> for free-form dicts

// ---------------------------------------------------------------------------
// Wave Stage (Section 2.1)
// ---------------------------------------------------------------------------

export enum WaveStage {
  Wave_1 = 'wave_1',
  Wave_2 = 'wave_2',
  Wave_3 = 'wave_3',
  Wave_4 = 'wave_4',
  Wave_5 = 'wave_5',
  Post_Wave = 'post_wave',
}

// ---------------------------------------------------------------------------
// Step Status (Section 2.2)
// ---------------------------------------------------------------------------

export enum StepStatus {
  PENDING = 'PENDING',
  IN_PROGRESS = 'IN_PROGRESS',
  COMPLETED = 'COMPLETED',
  BLOCKED = 'BLOCKED',
}

// ---------------------------------------------------------------------------
// Step Responsibility (Section 2.2)
// ---------------------------------------------------------------------------

export enum StepResponsibility {
  AI = 'ai',
  TC = 'tc',
  PO = 'po',
  HUMAN = 'human',
}

// ---------------------------------------------------------------------------
// Project Host Status (Section 2.3 + Sign-Off state machine)
// ---------------------------------------------------------------------------

export enum ProjectHostStatus {
  ACTIVE = 'ACTIVE',
  LONG_TERM_SEDIMENTATION = 'LONG_TERM_SEDIMENTATION',
  NEEDS_REMEDIATION = 'NEEDS_REMEDIATION',
}

// ---------------------------------------------------------------------------
// Goal Progress (Section 2.3 — 3 goals: A/B/C)
// ---------------------------------------------------------------------------

export interface GoalProgress {
  name: string;
  completionRate: number; // 0-100
  details: string;
}

// ---------------------------------------------------------------------------
// Project Host (Section 2.1 + 2.3)
// ---------------------------------------------------------------------------

export interface ProjectHost {
  projectId: string;
  name: string;
  currentWave: WaveStage;
  overallProgress: number; // 0-100
  status: ProjectHostStatus;
  goalA: GoalProgress; // Complete Semantic Layer
  goalB: GoalProgress; // High-Executability Cases
  goalC: GoalProgress; // PO/PM Decision Report
  casesTotal: number;
  casesGenerated: number;
  casesExecuted: number;
  passRate: number; // 0-100
  coverageRate: number; // 0-100
  createdAt: string;
  updatedAt: string;
}

// ---------------------------------------------------------------------------
// Step Output (Section 2.2 — output file metadata)
// ---------------------------------------------------------------------------

export interface StepOutput {
  fileName: string;
  filePath: string;
  summary?: Record<string, unknown>;
  available: boolean; // whether file is ready (uploaded)
}

// ---------------------------------------------------------------------------
// Project Host Step (Section 2.2 — 6-step Wave flow)
// ---------------------------------------------------------------------------

export interface ProjectHostStep {
  stepId: string;
  wave: WaveStage;
  name: string;
  responsibility: StepResponsibility;
  status: StepStatus;
  inputs: string[]; // input file/checklist
  outputs: StepOutput[]; // output file list
  blockers: string[];
  startedAt?: string;
  completedAt?: string;
}

// ---------------------------------------------------------------------------
// Project Host Detail (project + steps combined API response)
// ---------------------------------------------------------------------------

export interface ProjectHostDetail {
  project: ProjectHost;
  steps: ProjectHostStep[];
}

// ---------------------------------------------------------------------------
// AI Output (Section 4 — standardized JSON emitted by AI CLI tools)
// Snake_case fields match the Python emitter's JSON exactly.
// ---------------------------------------------------------------------------

export interface AIOutput {
  project: string;
  wave: WaveStage;
  step: string;
  responsibility: StepResponsibility;
  completed_at: string; // ISO 8601
  inputs_used: string[];
  outputs: AIOutputFile[];
  quality_metrics: AIQualityMetrics;
  next_step_recommendation: string;
  blockers: string[];
}

export interface AIOutputFile {
  file_name: string;
  file_path: string;
  summary: Record<string, unknown>;
}

export interface AIQualityMetrics {
  completeness: number; // 0-1
  confidence: number; // 0-1
  notes: string;
}

// ---------------------------------------------------------------------------
// API Request Types
// ---------------------------------------------------------------------------

export enum SignOffDecision {
  APPROVED = 'APPROVED',
  NEEDS_REVISION = 'NEEDS_REVISION',
  REJECTED = 'REJECTED',
}

export interface SignOffRequest {
  decision: SignOffDecision;
  remediationPlan?: string;
  revisionNotes?: string;
}
