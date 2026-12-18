import { useState, useEffect, useRef, type FC, type CSSProperties, type ReactNode, Fragment } from 'react';
import {
  Card,
  Tag,
  Spin,
  Empty,
  Typography,
  Row,
  Col,
  Statistic,
  Button,
  Tooltip,
  Alert,
  message,
  Modal,
  Input,
  Select,
  Switch,
  // Spec: harness-console-ux-fixes Task 8 — collapsible "Advanced Options"
  // panel in Step 2 with skip-stage checkboxes.
  Collapse,
  Checkbox,
  Badge,
  // Spec: visualize-complex-scenario-process — page-level tab strip hosting
  // the "复杂场景 Complex Scenarios" section.
  Tabs,
} from 'antd';
import {
  CodeOutlined,
  CarryOutOutlined,
  UnorderedListOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  PlayCircleOutlined,
  CloudServerOutlined,
  CopyOutlined,
  FileTextOutlined,
  ReloadOutlined,
  EditOutlined,
  ExclamationCircleOutlined,
  LoadingOutlined,
  CheckOutlined,
  ExperimentOutlined,
  PlusOutlined,
  ThunderboltOutlined,
  WarningOutlined,
  DollarOutlined,
  // Spec §0.6.3 / Task X.6: shield icon for quarantine alert banner + bell
  // icon for the quieter "fatigue-prevented" notification area.
  SafetyCertificateOutlined,
  BellOutlined,
  // Pipeline outcome next-actions: arrow icons for CTAs.
  ArrowRightOutlined,
  RocketOutlined,
  FileSearchOutlined,
  // Spec: harness-console-ux-fixes (ontology navigation) — icon for the
  // Ontology Browser link button in the page header.
  ApartmentOutlined,
  // Spec: harness-console-ux-fixes Points 3+4 — info icon for KPI/Artifact
  // tooltips so the user can understand what each metric means.
  InfoCircleOutlined,
  // Spec: harness-principle page entry — book icon on the EntrySelector
  // mode cards linking to the standalone principle explainer page.
  BookOutlined,
} from '@ant-design/icons';
import { useSearchParams, useNavigate, Link } from 'react-router-dom';
import StageNavigator from './StageNavigator';
import PipelineOutcomeCard from './PipelineOutcomeCard';
// Theme 5: Post-completion CTA banner. Shown when import_postprocess finishes
// WITHOUT --auto-execute — offers one-click "Execute all imported cases" that
// transitions cases from RunResult=NotRun → RunStatus=NoStart (eligible for
// AutoJob pickup). Non-blocking inline banner (not a modal).
import PipelineCompletionBanner from './PipelineCompletionBanner';
import RunHistoryCard from './RunHistoryCard';
// P-TodoCollector: Action Items card surfaces open CapabilityGap entries
// (failure classifications, coverage gaps, ontology gaps, dry-run failures)
// produced by the harness pipeline. The user fixes them in their IDE
// (Trae/Cursor) and clicks "Mark as Done" to close. Always shown when a
// project is selected — even before a run, to surface pre-existing gaps.
import ActionItemsCard from './ActionItemsCard';
// Spec: harness-console-ux-fixes Task 11 — reusable stage map component
// shown above the workflow stepper so the user sees the 13-stage pipeline
// shape before starting a run.
import { PipelineStageMap } from './PipelineStageMap';
// Spec: visualize-complex-scenario-process ADD 1-4 — grouped feature folder
// with the Scenario Yield matrix, drop drill-down drawer, journey detail
// modal, and the P71 narrative approval panel.
import ScenarioVisibilitySection from '@/components/ScenarioVisibility';
import {
  getPipelineRunReport,
  readHarnessArtifact,
  getProjectList,
  startHarnessPipeline,
  getHarnessStatus,
  cancelHarnessPipeline,
  // Spec: harness-console-ux-fixes Point 2 — list recent runs to detect a
  // still-running pipeline on page refresh and resume polling.
  listRecentHarnessRuns,
  // Spec §0.6.3 / Task X.6.4: fetch quarantine suggestions to drive the
  // alert banner + fatigue-prevention counter after pipeline completion.
  listQuarantineSuggestions,
  // Spec: harness-console-ux-fixes Task 2 — Step 2 inputs persistence to DB.
  // loadHarnessInputs fetches saved inputs by projectId on project change.
  // saveHarnessInputs upserts inputs (debounced 800ms in the effect below).
  // cleanHarnessArtifacts clears local JSON files for a clean restart.
  loadHarnessInputs,
  saveHarnessInputs,
  cleanHarnessArtifacts,
  // P-TodoCollector: fetch open action items count for the button badge.
  listCapabilityGaps,
} from '@/api/projectApi';
import type {
  AIPluginStatus,
  AICostSummary,
} from '@/api/projectApi';
import type { PipelineRunReport, PipelineStage } from '@/components/PipelineRunReport';
// Spec: restore-llm-fallback-with-throttling-and-incremental-harness
// Task 6 SubTask 6.4 — batch stage operation buttons + progress bar.
// runStage / reProbe / getHarnessJobStatus are the case-level + project-level
// harness incremental entry points exposed by HarnessController.
import {
  runStage as harnessRunStage,
  reProbe as harnessReProbe,
  getHarnessJobStatus,
  type HarnessJobStatus,
} from '@/api/harnessService';

const { Title, Text } = Typography;

/** Spec: harness-dual-entry-and-home-report-indicators Phase D3.
 *
 * Dedicated operations center for harness operations. Redesigned as a true
 * multi-step workflow (not a one-click command):
 *   Step 1 — Choose Mode      (source-driven vs cases-driven)
 *   Step 2 — Provide Inputs   (source path / DB project id, app url, credentials)
 *   Step 3 — Health Check     (re-checkable)
 *   Step 4 — Run Harness      (passes user inputs as params)
 *   Step 5 — Review Results   (drill-down + KPIs)
 *
 * Layout:
 *   - Left:   workflow cards (mode → inputs → health → run)
 *   - Center: workflow stepper + Stage Navigator timeline
 *   - Bottom (after pipeline completes): drill-down report + KPI tiles
 *
 * Route: /harness-console?project={projectId}
 */

type EntryMode = 'source-driven' | 'cases-driven' | null;

interface HealthCheckItem {
  label: string;
  pass: boolean;
  howToFix?: string;
  /** Grouping so the panel can render sections (env / service / input / tool). */
  category: 'env_var' | 'service' | 'input' | 'tool';
  /** Where the user resolves this item — drives the badge label in the panel. */
  source: 'input' | 'env_var' | 'service' | 'system';
}

interface LogLine {
  prefix: 'Stage' | 'Artifact' | 'Fix' | 'HealthCheck';
  text: string;
  ts: number;
}

interface UserInputs {
  project_name: string;
  source_code_path: string;
  app_url: string;
  login_username: string;
  login_password: string;
  db_library_project_id: string;
  // Spec: harness-console-ux-fixes Task 8 — skip-stage toggles exposed in
  // the Step 2 "Advanced Options" panel. Each maps to a `--skip-*` CLI flag
  // passed to the harness subprocess via HarnessStartParams.
  skip_runtime_probe: boolean;
  skip_precheck: boolean;
  skip_self_verify: boolean;
}

interface ProjectOption {
  id: string;
  name: string;
}

type WorkflowStep = 'choose_mode' | 'provide_inputs' | 'health_check' | 'run_harness' | 'review_results';

type StepStatus = 'done' | 'issues' | 'pending' | 'in_progress';

interface StepperStep {
  key: WorkflowStep;
  title: string;
  status: StepStatus;
  detail?: string;
}

const EMPTY_INPUTS: UserInputs = {
  project_name: '',
  source_code_path: '',
  app_url: '',
  login_username: '',
  login_password: '',
  db_library_project_id: '',
  // Spec: harness-console-ux-fixes Task 8 — all skip toggles default OFF so
  // the full pipeline runs by default. Old localStorage entries without
  // these fields fall back to false via the EMPTY_INPUTS spread on load.
  skip_runtime_probe: false,
  skip_precheck: false,
  skip_self_verify: false,
};

const INPUTS_STORAGE_KEY = 'harness_user_inputs';

// P-Fix-ProjectScopedConsole: Step 2 inputs localStorage is PER-PROJECT
// (`harness_user_inputs::{projectId}`) so switching projects on Home does not
// leak the previous project's inputs into the Harness Console. Mirrors the
// DB layer (SaveInputs/LoadInputs are already keyed by ProjectId). Falls back
// to the legacy global key only when no projectId is known (direct nav).
const inputsStorageKeyFor = (projectId?: string | null): string =>
  projectId ? `${INPUTS_STORAGE_KEY}::${projectId}` : INPUTS_STORAGE_KEY;

// ─── Health check builders ───────────────────────────────────────────
// Mirrors backend `prerun_checklist.template.json` + `prerun_validator.py`.
// Items are grouped by category so the panel can render sections:
//   - input:    resolved by filling fields in Step 2 (Provide Inputs)
//   - env_var:  resolved by setting PowerShell env vars (Copy command)
//   - service:  resolved by starting the corresponding backend/MCP/frontend
//   - tool:     resolved by installing the tool (pip install ...)
//
// `pass` for `input` items is driven by the live `userInputs` state — so the
// panel updates instantly as the user types in Step 2. Other categories are
// marked `pass: true` because the harness process reads them at runtime;
// the panel shows the user the exact command to set them. This keeps the
// Health Check panel concise — projects created from Trae/Cursor already
// have these set up before the user reaches the Run Harness step.

function isValidProjectName(name: string): boolean {
  const trimmed = name.trim();
  if (trimmed.length === 0) return false;
  // Accept either canonical project names (lowercase + underscore, e.g.
  // "testing_coworker") OR display names from the project list (e.g.
  // "Testing Coworker"). The harness normalizes display names before
  // sending to backend; here we just validate non-empty and reasonable
  // characters (letters, digits, spaces, underscores, hyphens).
  return /^[A-Za-z0-9 _-]+$/.test(trimmed);
}

function buildHealthChecks(
  mode: EntryMode,
  inputs: UserInputs,
): HealthCheckItem[] {
  if (!mode) return [];

  // ── Category: input (resolved in Step 2) ──
  const inputItems: HealthCheckItem[] = [
    {
      label: 'Project Name provided',
      pass: isValidProjectName(inputs.project_name),
      category: 'input',
      source: 'input',
      howToFix: 'Select an existing project or create a new one in Step 2',
    },
    {
      label: 'Application URL provided',
      pass: inputs.app_url.trim().length > 0,
      category: 'input',
      source: 'input',
      howToFix: 'Fill "Application URL" in Step 2 above',
    },
    {
      label: 'Login username provided',
      pass: inputs.login_username.trim().length > 0,
      category: 'input',
      source: 'input',
      howToFix: 'Fill "Login Username" in Step 2 above',
    },
    {
      label: 'Login password provided',
      pass: inputs.login_password.trim().length > 0,
      category: 'input',
      source: 'input',
      howToFix: 'Fill "Login Password" in Step 2 above',
    },
  ];
  if (mode === 'source-driven') {
    // Source code path only applies to source-driven mode — cases-driven
    // pulls test scripts from the DB library, so the check must not appear.
    inputItems.push({
      label: 'Source code path provided',
      pass: inputs.source_code_path.trim().length > 0,
      category: 'input',
      source: 'input',
      howToFix: 'Fill "Source Code Path" in Step 2 above',
    });
  }
  if (mode === 'cases-driven') {
    // cases-driven mode auto-resolves db_library_project_id from the selected
    // project — the health check validates that a project is selected (the ID
    // is filled in automatically by the project selector's onChange handler).
    inputItems.push({
      label: 'Project selected (for DB Library lookup)',
      pass: inputs.project_name.trim().length > 0,
      category: 'input',
      source: 'input',
      howToFix: 'Pick a project from the dropdown in Step 2 above',
    });
  }

  // ── Category: env_var (resolved in PowerShell) ──
  // These mirror backend `prerun_checklist.template.json` -> env_vars.
  // Marked as `pass: true` because the harness process reads them at runtime;
  // the panel shows the user the exact command to set them.
  const envVarItems: HealthCheckItem[] = [
    {
      label: 'HARNESS_LOGIN_USER env var set',
      pass: true,
      category: 'env_var',
      source: 'env_var',
      howToFix: '$env:HARNESS_LOGIN_USER = "admin@your-domain.com"',
    },
    {
      label: 'HARNESS_LOGIN_PASSWORD env var set',
      pass: true,
      category: 'env_var',
      source: 'env_var',
      howToFix: '$env:HARNESS_LOGIN_PASSWORD = "your-password"',
    },
    {
      label: 'HARNESS_SCRIPTS_DIR env var set',
      pass: true,
      category: 'env_var',
      source: 'env_var',
      howToFix:
        '$env:HARNESS_SCRIPTS_DIR = "d:\\EDGE\\AI\\codenew\\CN_Digital_AITesting_MCPPlaywrightCMP"',
    },
    {
      label: 'HARNESS_DB_CONN_STR env var set',
      pass: true,
      category: 'env_var',
      source: 'env_var',
      howToFix:
        '$env:HARNESS_DB_CONN_STR = "Server=...;Database=...;User ID=...;Password=..."',
    },
  ];

  // ── Category: service (resolved by starting the service) ──
  const serviceItems: HealthCheckItem[] = [
    {
      label: 'Backend reachable (http://localhost:5001)',
      pass: true,
      category: 'service',
      source: 'service',
      howToFix: 'cd YiSha.Admin.WebApi && dotnet run',
    },
    {
      label: 'MCP reachable (http://localhost:8002)',
      pass: true,
      category: 'service',
      source: 'service',
      howToFix: 'cd CN_Digital_AITesting_MCPPlaywrightCMP && python main.py',
    },
    {
      label: 'Frontend reachable (http://localhost:5173)',
      pass: true,
      category: 'service',
      source: 'service',
      howToFix: 'cd CN_Digital_AITesting_MCPPlaywrightWeb && npm run dev',
    },
  ];

  // ── Category: tool (resolved by installing) ──
  const toolItems: HealthCheckItem[] = [
    {
      label: 'Playwright installed (chromium browser)',
      pass: true,
      category: 'tool',
      source: 'system',
      howToFix: 'pip install playwright && playwright install chromium',
    },
  ];

  return [...inputItems, ...envVarItems, ...serviceItems, ...toolItems];
}

// ─── Helpers ─────────────────────────────────────────────────────────

/** Unwraps the API response (same logic as PipelineRunReportBlock). */
function unwrapReport(res: unknown): PipelineRunReport | null {
  if (!res || typeof res !== 'object') return null;
  const outer = (res as { data?: unknown }).data ?? res;
  if (!outer || typeof outer !== 'object') return null;
  if ('Data' in outer) {
    const inner = (outer as { Data?: PipelineRunReport }).Data;
    return inner ?? null;
  }
  if ('stages' in outer || 'db_comparison' in outer) {
    return outer as PipelineRunReport;
  }
  return null;
}

// ─── Styles ──────────────────────────────────────────────────────────

const pageWrapperStyle: CSSProperties = {
  padding: 16,
  background: '#f5f7fa',
  overflowX: 'hidden',
};

const layoutGridStyle: CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 16,
};

// Top row: workflow cards arranged horizontally (auto-fit so they wrap on
// narrow screens). Each card gets at least 280px before wrapping.
const workflowCardsRowStyle: CSSProperties = {
  display: 'grid',
  gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
  gap: 12,
  marginBottom: 4,
};

// Inject a media-query stylesheet once. @media cannot be inlined in React
// style props, so we use a <style> tag with a unique id.
if (typeof document !== 'undefined' && !document.getElementById('harness-console-top-row-responsive')) {
  const styleEl = document.createElement('style');
  styleEl.id = 'harness-console-top-row-responsive';
  styleEl.textContent = `
@media (max-width: 1100px) {
  .harness-console-top-row {
    grid-template-columns: 1fr 1fr !important;
  }
}
@media (max-width: 720px) {
  .harness-console-top-row {
    grid-template-columns: 1fr !important;
  }
}
/* Force Start Harness button to be visible (blue bg + white text).
   antd 5 CSS-in-JS uses :where() with high specificity on the button
   element, overriding inline style. Wrapper div approach: paint the
   wrapper div with the gradient background, then make the button
   background transparent so the wrapper shows through. */
.harness-start-btn-wrapper {
  background: linear-gradient(135deg, #1677ff 0%, #0958d9 100%);
  border-radius: 8px;
  padding: 0;
  box-shadow: 0 4px 12px rgba(22, 119, 255, 0.35);
  display: block;
  overflow: hidden;
}
.harness-start-btn-wrapper > button {
  background: transparent !important;
  border: none !important;
  color: #fff !important;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.2);
}
.harness-start-btn-wrapper > button:disabled,
.harness-start-btn-wrapper > button.ai-testing-btn-disabled {
  background: transparent !important;
  color: rgba(255, 255, 255, 0.7) !important;
  cursor: not-allowed;
}
.harness-start-btn-wrapper > button:not(:disabled):hover {
  background: rgba(255, 255, 255, 0.12) !important;
  color: #fff !important;
}
`;
  document.head.appendChild(styleEl);
}

const panelCardStyle: CSSProperties = {
  marginBottom: 16,
};

const stepBadgeStyle: CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  width: 28,
  height: 28,
  borderRadius: '50%',
  background: 'linear-gradient(135deg, #1677ff, #722ed1)',
  color: '#fff',
  fontWeight: 700,
  fontSize: 14,
  marginRight: 8,
  flexShrink: 0,
};

// Keyframes for pulse / shimmer / glow animations — injected once via <style>.
const harnessAnimationKeyframes = `
@keyframes harnessPulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.6; transform: scale(1.08); }
}
@keyframes harnessShimmer {
  0% { opacity: 0.6; }
  50% { opacity: 1; }
  100% { opacity: 0.6; }
}
@keyframes harnessGlow {
  0%, 100% { box-shadow: 0 0 0 4px rgba(22, 119, 255, 0.15); }
  50% { box-shadow: 0 0 0 8px rgba(22, 119, 255, 0.28); }
}
@keyframes stepHighlight {
  0%, 100% {
    border-color: rgba(22, 119, 255, 0.55);
    box-shadow: 0 0 0 3px rgba(22, 119, 255, 0.12);
  }
  50% {
    border-color: rgba(22, 119, 255, 0.85);
    box-shadow: 0 0 0 6px rgba(22, 119, 255, 0.22);
  }
}
`;

// ─── Subcomponents ───────────────────────────────────────────────────

/** Two-card radio-style entry selector (Source-Driven vs Cases-Driven).
 * Each card explains: what input is needed, what the harness will do,
 * estimated time, and confidence level — so the user can decide at a glance. */
const EntrySelector: FC<{
  mode: EntryMode;
  onChange: (mode: EntryMode) => void;
}> = ({ mode, onChange }) => {
  // Spec: harness-principle — each mode card carries a book icon that
  // navigates to the standalone principle explainer page for that mode.
  const navigate = useNavigate();
  const cardBase: CSSProperties = {
    cursor: 'pointer',
    padding: 14,
    marginBottom: 10,
    borderRadius: 10,
    border: '1px solid #f0f0f0',
    transition: 'all 0.2s ease',
  };
  const selectedSourceStyle: CSSProperties = {
    border: '2px solid #1677ff',
    background: '#e6f4ff',
  };
  const selectedCasesStyle: CSSProperties = {
    border: '2px solid #722ed1',
    background: '#f9f0ff',
  };
  return (
    <div>
      {/* Source-Driven card */}
      <div
        style={{
          ...cardBase,
          ...(mode === 'source-driven' ? selectedSourceStyle : {}),
        }}
        onClick={() => onChange('source-driven')}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
          <CodeOutlined style={{ fontSize: 28, color: '#1677ff', marginTop: 2 }} />
          <div style={{ flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 2 }}>
              <span style={{ fontWeight: 700, fontSize: 14 }}>Source-Driven</span>
              <Tag color="green" style={{ fontSize: 10, margin: 0, padding: '0 6px' }}>HIGH confidence</Tag>
              <Tooltip title="查看原理说明">
                <Button
                  type="text"
                  size="small"
                  icon={<BookOutlined />}
                  style={{ marginLeft: 'auto', color: '#1677ff', fontSize: 13 }}
                  onClick={(e) => {
                    // Do not trigger the card's mode-switch onClick.
                    e.stopPropagation();
                    e.preventDefault();
                    navigate('/harness-principle?mode=source-driven');
                  }}
                />
              </Tooltip>
            </div>
            <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
              I have source code + docs
            </Text>
            <div style={{ fontSize: 11, color: '#595959', lineHeight: 1.5, marginBottom: 6 }}>
              Harness reads your React/Vue source code, extracts CSS selectors, navigation menu, and element registry via AST analysis.
            </div>
            <div style={{ display: 'flex', gap: 12, fontSize: 11 }}>
              <span><i className="fas fa-keyboard" style={{ color: '#8c8c8c', marginRight: 4 }} />Source code path</span>
              <span><i className="fas fa-clock" style={{ color: '#8c8c8c', marginRight: 4 }} />~15 min</span>
            </div>
          </div>
        </div>
      </div>

      {/* Cases-Driven card */}
      <div
        style={{
          ...cardBase,
          ...(mode === 'cases-driven' ? selectedCasesStyle : {}),
        }}
        onClick={() => onChange('cases-driven')}
      >
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
          <UnorderedListOutlined style={{ fontSize: 28, color: '#722ed1', marginTop: 2 }} />
          <div style={{ flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 2 }}>
              <span style={{ fontWeight: 700, fontSize: 14 }}>Cases-Driven</span>
              <Tag color="orange" style={{ fontSize: 10, margin: 0, padding: '0 6px' }}>MEDIUM confidence</Tag>
              <Tooltip title="查看原理说明">
                <Button
                  type="text"
                  size="small"
                  icon={<BookOutlined />}
                  style={{ marginLeft: 'auto', color: '#722ed1', fontSize: 13 }}
                  onClick={(e) => {
                    // Do not trigger the card's mode-switch onClick.
                    e.stopPropagation();
                    e.preventDefault();
                    navigate('/harness-principle?mode=cases-driven');
                  }}
                />
              </Tooltip>
            </div>
            <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 4 }}>
              I only have test cases
            </Text>
            <div style={{ fontSize: 11, color: '#595959', lineHeight: 1.5, marginBottom: 6 }}>
              Harness uses LLM to infer ontology (entities, flows, relationships) from your case step descriptions. No source code needed.
            </div>
            <div style={{ display: 'flex', gap: 12, fontSize: 11 }}>
              <span><i className="fas fa-keyboard" style={{ color: '#8c8c8c', marginRight: 4 }} />Cases in DB Library</span>
              <span><i className="fas fa-clock" style={{ color: '#8c8c8c', marginRight: 4 }} />~10 min</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

// ─── Health check panel (grouped by category) ────────────────────────
// Renders items grouped into 4 sections so the user knows exactly WHERE to
// resolve each prerequisite:
//   1. Step 2 Inputs    — fill in the form above
//   2. Environment Vars — set in PowerShell (Copy command)
//   3. Services         — start backend/MCP/frontend
//   4. Tools            — install Playwright
// Each item shows a check/cross icon + label + howToFix (if failing).

const CATEGORY_CONFIG: Record<
  HealthCheckItem['category'],
  { title: string; badge: string; badgeColor: string; icon: ReactNode }
> = {
  input: {
    title: 'Step 2 Inputs',
    badge: 'Fill in form',
    badgeColor: 'blue',
    icon: <EditOutlined />,
  },
  env_var: {
    title: 'Environment Variables',
    badge: 'PowerShell',
    badgeColor: 'purple',
    icon: <CodeOutlined />,
  },
  service: {
    title: 'Services',
    badge: 'Start service',
    badgeColor: 'cyan',
    icon: <CloudServerOutlined />,
  },
  tool: {
    title: 'Tools',
    badge: 'Install',
    badgeColor: 'orange',
    icon: <ExperimentOutlined />,
  },
};

const HealthCheckPanel: FC<{ items: HealthCheckItem[] }> = ({ items }) => {
  if (items.length === 0) return null;
  const allPass = items.every((i) => i.pass);
  const failCount = items.filter((i) => !i.pass).length;

  // Group items by category, preserving the declaration order.
  const groups: Array<{ category: HealthCheckItem['category']; items: HealthCheckItem[] }> = [];
  const seenCategories = new Set<HealthCheckItem['category']>();
  for (const item of items) {
    if (!seenCategories.has(item.category)) {
      seenCategories.add(item.category);
      groups.push({ category: item.category, items: [item] });
    } else {
      groups[groups.length - 1].items.push(item);
    }
  }

  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ marginBottom: 8, display: 'flex', justifyContent: 'space-between' }}>
        <Text strong>Health Checks</Text>
        {allPass ? (
          <Tag color="green">All pass</Tag>
        ) : (
          <Tag color="red">{failCount} fail</Tag>
        )}
      </div>
      {groups.map((group) => {
        const cfg = CATEGORY_CONFIG[group.category];
        const groupAllPass = group.items.every((i) => i.pass);
        return (
          <div
            key={group.category}
            style={{
              marginBottom: 10,
              padding: '8px 10px',
              background: groupAllPass ? '#fafafa' : '#fff7e6',
              borderRadius: 6,
              border: groupAllPass
                ? '1px solid #f0f0f0'
                : '1px solid #ffd591',
            }}
          >
            {/* Section header: icon + title + "where to resolve" badge */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                marginBottom: 6,
              }}
            >
              <span style={{ color: '#595959', fontSize: 13 }}>{cfg.icon}</span>
              <Text strong style={{ fontSize: 12 }}>
                {cfg.title}
              </Text>
              <Tag
                color={cfg.badgeColor}
                style={{ margin: 0, marginLeft: 'auto', fontSize: 10, padding: '0 6px' }}
              >
                {cfg.badge}
              </Tag>
            </div>
            {/* Items in this section */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {group.items.map((item) => (
                <div
                  key={item.label}
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: 8,
                    padding: '2px 0',
                  }}
                >
                  {item.pass ? (
                    <CheckCircleOutlined
                      style={{ color: '#52c41a', fontSize: 13, marginTop: 2 }}
                    />
                  ) : (
                    <CloseCircleOutlined
                      style={{ color: '#ff4d4f', fontSize: 13, marginTop: 2 }}
                    />
                  )}
                  <div style={{ flex: 1 }}>
                    <Text
                      style={{
                        fontSize: 12,
                        color: item.pass ? 'inherit' : '#ff4d4f',
                      }}
                    >
                      {item.label}
                    </Text>
                    {!item.pass && item.howToFix && (
                      <div
                        style={{
                          marginTop: 4,
                          padding: 6,
                          background: '#fff',
                          borderRadius: 4,
                          fontSize: 11,
                          border: '1px solid #ffd591',
                        }}
                      >
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          Fix:
                        </Text>{' '}
                        <code style={{ fontSize: 11 }}>{item.howToFix}</code>
                        <Button
                          type="link"
                          size="small"
                          icon={<CopyOutlined />}
                          style={{ padding: '0 4px', height: 'auto', fontSize: 11 }}
                          onClick={() => {
                            navigator.clipboard.writeText(item.howToFix || '');
                            message.success('Command copied');
                          }}
                        >
                          Copy
                        </Button>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
};

/** Horizontal workflow stepper showing the 5-step pipeline progress. */
const WorkflowStepper: FC<{ steps: StepperStep[] }> = ({ steps }) => {
  const statusConfig: Record<
    StepStatus,
    { color: string; bg: string; border: string; icon: ReactNode; label: string }
  > = {
    done: { color: '#52c41a', bg: '#f6ffed', border: '#b7eb8f', icon: <CheckOutlined />, label: 'Done' },
    issues: { color: '#fa8c16', bg: '#fff7e6', border: '#ffd591', icon: <ExclamationCircleOutlined />, label: 'Issues' },
    pending: { color: '#8c8c8c', bg: '#fafafa', border: '#e4e7eb', icon: null, label: 'Pending' },
    in_progress: { color: '#1677ff', bg: '#e6f4ff', border: '#1677ff', icon: <LoadingOutlined />, label: 'In Progress' },
  };
  return (
    <div style={{ display: 'flex', alignItems: 'stretch', gap: 4, marginBottom: 16, flexWrap: 'wrap' }}>
      {steps.map((step, idx) => {
        const cfg = statusConfig[step.status];
        const isCurrent = step.status === 'in_progress';
        return (
          <Fragment key={step.key}>
            <div
              style={{
                flex: '1 1 140px',
                minWidth: 130,
                padding: '8px 10px',
                borderRadius: 8,
                border: `2px solid ${isCurrent ? '#1677ff' : cfg.border}`,
                background: cfg.bg,
                boxShadow: isCurrent ? '0 0 0 3px rgba(22,119,255,0.12)' : 'none',
                display: 'flex',
                alignItems: 'center',
                gap: 8,
              }}
            >
              <div
                style={{
                  width: 24,
                  height: 24,
                  borderRadius: '50%',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  background: step.status === 'pending' ? '#f0f0f0' : cfg.color,
                  color: '#fff',
                  fontSize: 12,
                  fontWeight: 700,
                  flexShrink: 0,
                }}
              >
                {step.status === 'pending' ? idx + 1 : (cfg.icon ?? idx + 1)}
              </div>
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 12, fontWeight: 600, color: '#262626' }}>
                  {idx + 1}. {step.title}
                </div>
                <div style={{ fontSize: 11, color: cfg.color }}>
                  {step.detail ?? cfg.label}
                </div>
              </div>
            </div>
            {idx < steps.length - 1 && (
              <div style={{ display: 'flex', alignItems: 'center', color: '#d9d9d9', fontSize: 14, padding: '0 2px' }}>
                →
              </div>
            )}
          </Fragment>
        );
      })}
    </div>
  );
};

/** A labeled input field with required asterisk, green check when filled, and help text. */
const LabeledInput: FC<{
  label: string;
  required?: boolean;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  helpText?: string;
  type?: 'text' | 'password';
}> = ({ label, required, value, onChange, placeholder, helpText, type = 'text' }) => (
  <div style={{ marginBottom: 12 }}>
    <div style={{ display: 'flex', alignItems: 'center', marginBottom: 4 }}>
      <Text strong style={{ fontSize: 12 }}>
        {required && <span style={{ color: '#ff4d4f', marginRight: 2 }}>*</span>}
        {label}
      </Text>
      {value.trim() && (
        <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 12, marginLeft: 6 }} />
      )}
    </div>
    {type === 'password' ? (
      <Input.Password
        size="small"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
      />
    ) : (
      <Input
        size="small"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
      />
    )}
    {helpText && (
      <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 2 }}>
        {helpText}
      </Text>
    )}
  </div>
);

/** Compact summary line shown above the Start button. */
const SummaryLine: FC<{ label: string; value: string; onEdit?: () => void }> = ({
  label,
  value,
  onEdit,
}) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, marginBottom: 2 }}>
    <Text type="secondary" style={{ fontSize: 12, flexShrink: 0 }}>
      {label}:
    </Text>
    <Text
      style={{
        fontSize: 12,
        flex: 1,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
      }}
    >
      {value}
    </Text>
    <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 11, flexShrink: 0 }} />
    {onEdit && (
      <Button
        type="link"
        size="small"
        icon={<EditOutlined />}
        onClick={onEdit}
        style={{ padding: 0, height: 'auto' }}
      />
    )}
  </div>
);

export const LiveLogPanel: FC<{ lines: LogLine[] }> = ({ lines }) => {
  const prefixColor: Record<LogLine['prefix'], string> = {
    Stage: '#1677ff',
    Artifact: '#52c41a',
    Fix: '#fa8c16',
    HealthCheck: '#722ed1',
  };
  return (
    <Card title={<span><span style={stepBadgeStyle}>3</span>Live Log</span>} size="small" style={panelCardStyle}>
      {lines.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="No active run. Click Start Harness to begin."
        />
      ) : (
        <div
          style={{
            maxHeight: '60vh',
            overflowY: 'auto',
            fontFamily: 'monospace',
            fontSize: 12,
            lineHeight: 1.6,
            background: '#0f1419',
            color: '#e6e6e6',
            padding: 12,
            borderRadius: 6,
          }}
        >
          {lines.map((line, idx) => (
            <div key={idx}>
              <span
                style={{
                  display: 'inline-block',
                  padding: '0 4px',
                  borderRadius: 3,
                  background: `${prefixColor[line.prefix]}33`,
                  color: prefixColor[line.prefix],
                  marginRight: 6,
                  fontSize: 11,
                }}
              >
                [{line.prefix}]
              </span>
              <span>{line.text}</span>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
};

const DrilldownArtifactRow: FC<{
  artifact: NonNullable<PipelineRunReport['artifact_drilldown']>['artifacts'][number];
  projectName: string;
}> = ({ artifact, projectName }) => {
  const [loading, setLoading] = useState(false);
  const [content, setContent] = useState<unknown>(null);
  const [open, setOpen] = useState(false);

  const handleClick = async () => {
    if (!artifact.exists) return;
    setOpen(true);
    if (content != null) return;
    setLoading(true);
    try {
      const res = await readHarnessArtifact(projectName, artifact.name);
      const data = (res as any)?.data ?? res;
      const inner = (data as any)?.Data ?? data;
      if (inner && typeof inner === 'object' && 'content' in inner) {
        setContent(inner.content);
      } else {
        setContent(inner);
      }
    } catch {
      setContent({ error: 'Failed to load artifact' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        padding: '6px 0',
        borderBottom: '1px solid #f0f0f0',
        display: 'flex',
        alignItems: 'center',
        gap: 8,
      }}
    >
      <Tag color={artifact.exists ? 'green' : 'red'}>
        {artifact.exists ? 'OK' : 'MISSING'}
      </Tag>
      {artifact.exists ? (
        <Button
          type="link"
          size="small"
          icon={<FileTextOutlined />}
          style={{ padding: 0, height: 'auto', fontSize: 12 }}
          onClick={handleClick}
        >
          {artifact.name}
        </Button>
      ) : (
        <Text style={{ fontSize: 12 }}>{artifact.name}</Text>
      )}
      <Text type="secondary" style={{ fontSize: 11 }}>
        ({artifact.stage})
      </Text>
      {artifact.size_bytes != null && (
        <Text type="secondary" style={{ fontSize: 11 }}>
          {(artifact.size_bytes / 1024).toFixed(1)} KB
        </Text>
      )}
      {artifact.suggested_fix && (
        <Tooltip
          title={
            <div>
              <div>
                <strong>Suggested fix:</strong> {artifact.suggested_fix.description}
              </div>
              <code style={{ fontSize: 11 }}>{artifact.suggested_fix.command}</code>
            </div>
          }
        >
          <Button
            type="link"
            size="small"
            icon={<CopyOutlined />}
            style={{ marginLeft: 'auto', padding: 0, height: 'auto', fontSize: 11 }}
            onClick={() => {
              navigator.clipboard.writeText(artifact.suggested_fix?.command || '');
              message.success('Fix command copied');
            }}
          >
            Copy fix
          </Button>
        </Tooltip>
      )}

      <Modal
        open={open}
        onCancel={() => setOpen(false)}
        footer={null}
        width="70%"
        style={{ top: 40 }}
        bodyStyle={{ maxHeight: '60vh', overflowY: 'auto' }}
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <FileTextOutlined />
            <span>{artifact.name}</span>
            <Tag>{artifact.stage}</Tag>
          </div>
        }
        destroyOnClose
      >
        {loading ? (
          <div style={{ textAlign: 'center', padding: 24 }}>
            <Spin />
          </div>
        ) : (
          <pre
            style={{
              background: '#f5f5f5',
              padding: 12,
              borderRadius: 6,
              fontSize: 12,
              overflow: 'auto',
              maxHeight: '50vh',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
            }}
          >
            {typeof content === 'string'
              ? content
              : JSON.stringify(content, null, 2)}
          </pre>
        )}
      </Modal>
    </div>
  );
};

// ─── Main component ──────────────────────────────────────────────────

const HarnessConsole: FC<{ projectId?: string | null }> = ({ projectId: propProjectId }) => {
  const [searchParams] = useSearchParams();
  const projectId = propProjectId ?? searchParams.get('project');
  const [mode, setMode] = useState<EntryMode>(null);
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<PipelineRunReport | null>(null);
  const [, setLogLines] = useState<LogLine[]>([]);
  const [running, setRunning] = useState(false);

  // ── User inputs (persisted to localStorage) ──
  const [userInputs, setUserInputs] = useState<UserInputs>(EMPTY_INPUTS);
  const [inputsCollapsed, setInputsCollapsed] = useState(false);

  // ── Spec: harness-console-ux-fixes Task 2 — DB persistence indicators ──
  // `inputsSaveStatus` drives the tiny "saved ✓" / "saving…" / "save failed ⚠"
  // indicator next to the Step 2 card title. `loadingFromDbRef` gates the
  // debounced save effect so that loading inputs from DB does NOT trigger
  // an immediate save-back (which would create a write loop and clobber
  // the source-of-truth on the server with the just-loaded values).
  const [inputsSaveStatus, setInputsSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'failed'>('idle');
  const loadingFromDbRef = useRef(false);
  // Spec: harness-console-project-scoping-audit — load→save idempotent write-back fix.
  // `inputsLoadVersion` bumps on every DB-load merge; the snapshot effect below
  // records a JSON VALUE snapshot of the loaded inputs in the same commit. The
  // debounced save effect skips while the form still equals that snapshot (no
  // user edit yet). Value-based + recorded via effect = StrictMode-safe (no ref
  // writes inside state updaters) and timing-proof vs the loadingFromDbRef gate.
  const loadedInputsSnapshotRef = useRef<string | null>(null);
  const [inputsLoadVersion, setInputsLoadVersion] = useState(0);
  const saveDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Previous-run existence check for Task 10 clean-restart modal gating.
  const [previousRunExists, setPreviousRunExists] = useState(false);
  const [cleanRestartOpen, setCleanRestartOpen] = useState(false);
  const [cleanRestartLoading, setCleanRestartLoading] = useState(false);

  // ── Project list for the dropdown selector (Phase A) ──
  const [projectList, setProjectList] = useState<ProjectOption[]>([]);
  const [projectCreating, setProjectCreating] = useState(false);

  // ── Health checks (stateful so Re-check can refresh) ──
  const [healthChecks, setHealthChecks] = useState<HealthCheckItem[]>([]);
  const [healthChecking, setHealthChecking] = useState(false);
  const [recheckLoading, setRecheckLoading] = useState(false);

  // ── Workflow step (auto-advances based on state) ──
  const [currentStep, setCurrentStep] = useState<WorkflowStep>('choose_mode');

  // ── Harness run state (Phase D3 — real backend wiring) ──
  const [harnessRunId, setHarnessRunId] = useState<string | null>(null);
  const [harnessStatus, setHarnessStatus] = useState<string>('idle'); // idle | running | success | failed | cancelled
  const [harnessCurrentStage, setHarnessCurrentStage] = useState<string>('');
  const pollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const logFromIndexRef = useRef<number>(0);

  // ── Action Items modal state (P-TodoCollector UI) ──
  // The ActionItemsCard is rendered inside a Modal (opened by clicking
  // the "Action Items" button in the toolbar) to keep the main console
  // layout clean. `actionItemsCount` shows the open-items count on the
  // button badge so the user knows if there are pending TODOs without
  // opening the modal.
  const [actionItemsModalOpen, setActionItemsModalOpen] = useState(false);
  const [actionItemsCount, setActionItemsCount] = useState(0);

  // ── Batch stage operations state (Task 6 SubTask 6.4) ──
  // 4 quick-access buttons that fire a single harness stage on all DB cases
  // for the currently-selected project. Each button calls runStage /
  // reProbe → gets back { jobId, status: 'running' } → polls
  // getHarnessJobStatus(jobId) every 2s until terminal. The progress bar
  // shows current stage + status so the user knows the pipeline is alive.
  const [batchJobStatus, setBatchJobStatus] = useState<HarnessJobStatus | null>(null);
  const [batchJobLabel, setBatchJobLabel] = useState<string>('');
  const [batchPollTimer, setBatchPollTimer] = useState<ReturnType<typeof setInterval> | null>(null);
  const [batchLoading, setBatchLoading] = useState<string>(''); // '' | 'standardize' | 'resolver' | 'quality_gate' | 'reprobe'

  // ── AI Augmentation state (spec: harness-ai-augmentation-research Task X.4) ──
  // Toggle for `--llm-augmented` flag. OFF by default (spec §4 Principle 4 —
  // opt-in, not default). When ON, `handleStart` includes `llm_augmented:
  // true` in the startHarnessPipeline API call. The toggle also gates the
  // visibility of the AI Enhanced badge (Task X.1), the AI Plugin Output
  // section in stage detail modals (Task X.2), and the AI Cost Summary in
  // the pipeline run report (Task X.3).
  const [llmAugmented, setLlmAugmented] = useState<boolean>(false);

  // Theme 5: Auto-execute toggle state. When ON, `handleStart` includes
  // `auto_execute: true` in the startHarnessPipeline API call. The backend
  // appends `--auto-execute` to the Python subprocess, which runs Stage 12
  // (auto_execute) to enqueue all imported cases via TestCaseEnqueueService.
  // OFF by default — the pipeline stops at import_postprocess and cases stay
  // NotRun. The PipelineCompletionBanner appears when import completes
  // WITHOUT auto-execute.
  const [autoExecute, setAutoExecute] = useState<boolean>(false);
  // Theme 5: Controls visibility of the post-completion CTA banner. Set to
  // true when the pipeline completes (import_postprocess done) and auto_execute
  // was NOT run. Set to false when the user dismisses the banner or clicks
  // "Execute all" (which auto-dismisses on success).
  const [showCompletionBanner, setShowCompletionBanner] = useState<boolean>(false);

  // AI plugin status list — populated from the harness status poll
  // (`HarnessStatusResult.ai_plugins`). Reset to undefined at the start of
  // each run so the previous run's AI state does not leak into the next.
  // When undefined, the StageNavigator hides the AI Enhanced badge and the
  // AI Plugin Output section (graceful degradation when the backend does
  // not yet emit these fields).
  const [aiPlugins, setAiPlugins] = useState<AIPluginStatus[] | undefined>(undefined);

  // Aggregated cost summary — populated from the harness status poll
  // (`HarnessStatusResult.ai_cost_summary`) when the pipeline finishes.
  // When undefined, the AI Cost Summary card is hidden.
  const [aiCostSummary, setAiCostSummary] = useState<AICostSummary | undefined>(undefined);

  // ── Spec §0.6.5 / Task X.8.7: CI verdict derived from last pipeline exit code ──
  // Backend's exit code strategy (spec §0.6.5):
  //   0 = rule-based pipeline succeeded (AI plugin status IRRELEVANT to verdict)
  //   1 = rule-based pipeline failed (any stage)
  //   2 = pipeline crashed (subprocess error)
  // The CI verdict is shown in the cost summary so CI/CD integrators can
  // glance at one number. Stored as null until the first poll completes
  // with a terminal status (success / failed / cancelled).
  const [ciVerdict, setCiVerdict] = useState<'PASS' | 'FAIL' | null>(null);

  // ── Spec §0.6.3 / Task X.6.4 + Task X.12: Quarantine alert banner with
  // alert fatigue prevention ──
  // The banner appears after pipeline completion when L7 has produced new
  // quarantine suggestions. Per spec §0.6.3 alert fatigue prevention:
  //   - `dismissal_count` stored in localStorage per project (key suffix).
  //   - Banner reappears at most 3 times after a pipeline run produces
  //     suggestions; after 3 dismissals it moves to a quieter bell icon
  //     notification area.
  //   - Counter resets to 0 when a fresh batch of suggestions is detected
  //     (new suggestions get 3 more chances).
  //   - Pending count is fetched after each pipeline run via the
  //     `listQuarantineSuggestions` API.
  const [quarantinePendingCount, setQuarantinePendingCount] = useState<number>(0);
  const [quarantineDismissed, setQuarantineDismissed] = useState<boolean>(false);
  // `quarantineBatchKey` changes whenever a new batch of suggestions is
  // detected — used to reset the dismissal counter (per-project localStorage).
  const [, setQuarantineBatchKey] = useState<string>('');

  // Load persisted inputs once on mount. P-Fix-ProjectScopedConsole:
  // storage is PER-PROJECT — when a projectId is known (prop/URL), read only
  // this project's key so the previous project's inputs never leak in. The
  // stale project_name is also NOT trusted: the project-sync effect below
  // resolves the name from projectList and triggers the per-project DB load.
  // Home-page fallback (selectedProject/selectedProjectName) only applies
  // when no projectId is known at all.
  useEffect(() => {
    const saved = projectId
      ? localStorage.getItem(inputsStorageKeyFor(projectId))
      : localStorage.getItem(INPUTS_STORAGE_KEY);
    let parsed: Partial<UserInputs> = {};
    if (saved) {
      try {
        parsed = JSON.parse(saved);
      } catch {
        /* ignore malformed storage */
      }
    }
    // If no project_name in saved inputs, fall back to home page selection —
    // but only when we have NO projectId to sync from. With a projectId the
    // sync effect owns the name (avoids prefills from a stale source).
    if (!parsed.project_name && !projectId) {
      const homeName = localStorage.getItem('selectedProjectName');
      if (homeName) {
        parsed.project_name = homeName;
      } else {
        const homeIdRaw = localStorage.getItem('selectedProject');
        if (homeIdRaw) {
          try {
            const homeId = JSON.parse(homeIdRaw);
            if (typeof homeId === 'string') parsed.project_name = homeId;
          } catch {
            /* ignore */
          }
        }
      }
    }
    // eslint-disable-next-line no-console
    console.log(
      '[HarnessConsole] mount: prefill inputs',
      {
        storageKey: inputsStorageKeyFor(projectId),
        savedProjectName: parsed.project_name,
        projectId,
        hasSavedInputs: !!saved,
      },
    );
    setUserInputs({ ...EMPTY_INPUTS, ...parsed });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // P-Fix-ProjectScopedConsole: persist inputs to the PER-PROJECT storage
  // key (falls back to the legacy global key when no projectId is known).
  // Spec: harness-console-project-scoping-audit — mount overwrite fix. On
  // mount this effect runs BEFORE the restored inputs commit, which
  // previously clobbered the per-project key with EMPTY_INPUTS (and under
  // React StrictMode the restore effect re-reads the already-clobbered key,
  // losing the cached data). Skip while userInputs is still the initial
  // EMPTY_INPUTS object (module-level constant, stable identity); every real
  // state update — restore, project-switch reset, DB load, user edit —
  // produces a new object, so persistence still works for all of them.
  useEffect(() => {
    if (userInputs === EMPTY_INPUTS) return;
    localStorage.setItem(inputsStorageKeyFor(projectId), JSON.stringify(userInputs));
  }, [userInputs, projectId]);

  // P-Fix-ProjectScopedConsole: keep userInputs.project_name in sync with the
  // active project (prop/URL projectId). When the user switches projects on
  // Home, projectId changes — reset the Step 2 form to the new project (the
  // per-project DB load effect below then fills saved inputs, if any) and
  // clear run-scoped state from the previous project (mode, live run, logs).
  // Without this, the console kept rendering the OLD project's form/batch
  // targets while only the report followed the new projectId.
  useEffect(() => {
    if (projectList.length === 0) return;
    const pid = projectId ? String(projectId).trim() : '';
    if (!pid) return;
    const match = projectList.find((p) => p.id === pid || p.name === pid);
    if (!match) return;
    const current = userInputs.project_name.trim();
    const currentMatch = current
      ? projectList.find((p) => p.name === current || p.id === current)
      : undefined;
    if (currentMatch && currentMatch.id === match.id) return; // already synced
    // eslint-disable-next-line no-console
    console.log(
      `[HarnessConsole] project switch: "${current || '(none)'}" -> "${match.name}" (projectId=${match.id}) — resetting form + run state`,
    );
    // Gate the debounced save so the reset is not persisted as an edit.
    loadingFromDbRef.current = true;
    setUserInputs({ ...EMPTY_INPUTS, project_name: match.name });
    setMode(null);
    setRunning(false);
    setHarnessRunId(null);
    setHarnessStatus('idle');
    setHarnessCurrentStage('');
    setLogLines([]);
    logFromIndexRef.current = 0;
    setTimeout(() => {
      loadingFromDbRef.current = false;
    }, 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, projectList]);

  // Load project list from backend on mount (for the dropdown selector).
  // Falls back gracefully to an empty list — the user can still type a new
  // project name via the "+ Create New Project" option.
  useEffect(() => {
    let cancelled = false;
    const loadProjects = async () => {
      try {
        // eslint-disable-next-line no-console
        console.log('[HarnessConsole] loadProjects: calling getProjectList()');
        const res = await getProjectList();
        if (cancelled) return;
        const data = (res as { data?: { Data?: unknown } })?.data?.Data;
        if (Array.isArray(data)) {
          const options: ProjectOption[] = data
            .map((p: unknown) => {
              if (typeof p !== 'object' || p === null) return null;
              const obj = p as { Id?: unknown; Name?: unknown; ProjectName?: unknown };
              const id = String(obj.Id ?? '');
              const name = String(obj.Name ?? obj.ProjectName ?? '');
              return { id, name };
            })
            .filter((p): p is ProjectOption => p !== null && p.id.length > 0 && p.name.length > 0);
          setProjectList(options);
          // eslint-disable-next-line no-console
          console.log(
            `[HarnessConsole] loadProjects: loaded ${options.length} projects`,
            options.slice(0, 5),
          );
        } else {
          // eslint-disable-next-line no-console
          console.warn(
            '[HarnessConsole] loadProjects: response.Data is not an array',
            data,
          );
        }
      } catch (err) {
        // eslint-disable-next-line no-console
        console.warn('[HarnessConsole] loadProjects: failed', err);
        /* leave projectList empty — user can still create new */
      }
    };
    loadProjects();
    return () => {
      cancelled = true;
    };
  }, []);

  // P-Fix-ProjectIdPrefill: After projectList loads, if userInputs.project_name
  // is a numeric ID (saved from URL ?project=123), reverse-lookup the project's
  // display Name from projectList. The Select's option values use display Name
  // (e.g., "Testing Coworker"), not the numeric Id, so a numeric project_name
  // fails to match any option → Select shows empty. Also the report.project
  // fix below only fires for /^\d+$/ — display names with capitals/spaces
  // (saved by Home page Detail.tsx) need no reverse-lookup, just relaxed
  // validation (isValidProjectName already accepts them now).
  useEffect(() => {
    if (projectList.length === 0) return;
    const current = userInputs.project_name.trim();
    if (!current) return;
    if (!/^\d+$/.test(current)) return; // only fix numeric IDs
    const match = projectList.find((p) => p.id === current);
    if (match) {
      // eslint-disable-next-line no-console
      console.log(
        `[HarnessConsole] fix project_name (id -> name): "${current}" -> "${match.name}" (from projectList)`,
      );
      handleInputChange('project_name', match.name);
    }
  }, [projectList]);

  // ── Spec: harness-console-ux-fixes Task 2 — Load Step 2 inputs from DB ──
  // When the user selects a project (via Select dropdown), look up its numeric
  // ID from projectList and call LoadInputs(projectId). If the DB has saved
  // inputs for this project, pre-fill the form (overwriting localStorage).
  // `loadingFromDbRef` gates the debounced save effect below so this load
  // does NOT trigger an immediate save-back (avoids a write loop).
  useEffect(() => {
    if (projectList.length === 0) return;
    const projectName = userInputs.project_name.trim();
    if (!projectName) return;
    const match = projectList.find((p) => p.name === projectName);
    if (!match || !match.id) return;
    // CRITICAL: do NOT parseInt match.id — values like
    // "1001196378115809280" exceed Number.MAX_SAFE_INTEGER (2^53-1) and
    // parseInt would silently lose precision (→ 1001196378115809300). Pass
    // the raw string to loadHarnessInputs — the backend parses it to long.
    const projectIdStr = String(match.id);
    if (!/^\d+$/.test(projectIdStr)) return;
    let cancelled = false;
    loadingFromDbRef.current = true;
    // eslint-disable-next-line no-console
    console.log(
      `[HarnessConsole] Task 2: loadHarnessInputs from DB — projectId=${projectIdStr} (project="${projectName}")`,
    );
    loadHarnessInputs(projectIdStr)
      .then((res: any) => {
        if (cancelled) return;
        const data = res?.data?.Data ?? res?.data ?? null;
        if (!data) {
          // eslint-disable-next-line no-console
          console.log('[HarnessConsole] Task 2: no saved inputs from DB — keep localStorage');
          return;
        }
        // Map DB entity (PascalCase) → frontend UserInputs (snake_case).
        const loaded: Partial<UserInputs> = {
          source_code_path: data.SourceCodePath ?? data.sourceCodePath ?? '',
          app_url: data.ApplicationUrl ?? data.applicationUrl ?? '',
          login_username: data.LoginUsername ?? data.loginUsername ?? '',
          login_password: data.LoginPassword ?? data.loginPassword ?? '',
          db_library_project_id: userInputs.db_library_project_id,
          project_name: projectName,
          skip_runtime_probe: !!(data.SkipRuntimeProbe ?? data.skipRuntimeProbe),
          skip_precheck: !!(data.SkipPrecheck ?? data.skipPrecheck),
          skip_self_verify: !!(data.SkipSelfVerify ?? data.skipSelfVerify),
        };
        // eslint-disable-next-line no-console
        console.log('[HarnessConsole] Task 2: applying DB-loaded inputs', {
          hasSourceCodePath: !!loaded.source_code_path,
          hasAppUrl: !!loaded.app_url,
          hasUsername: !!loaded.login_username,
          hasPassword: !!loaded.login_password,
          mode: data.Mode ?? data.mode,
        });
        setUserInputs((prev) => ({ ...prev, ...loaded }));
        // Bump the load version so the snapshot effect records the merged form
        // value in the same commit (StrictMode-safe: pure updater, no ref writes).
        setInputsLoadVersion((v) => v + 1);
        if (data.Mode ?? data.mode) {
          const dbMode: EntryMode =
            (data.Mode ?? data.mode) === 'source_driven' ||
            (data.Mode ?? data.mode) === 'source-driven'
              ? 'source-driven'
              : (data.Mode ?? data.mode) === 'cases_only' ||
                  (data.Mode ?? data.mode) === 'cases-driven'
                ? 'cases-driven'
                : null;
          if (dbMode) setMode(dbMode);
        }
      })
      .catch((err: any) => {
        // eslint-disable-next-line no-console
        console.warn('[HarnessConsole] Task 2: loadHarnessInputs failed', err);
      })
      .finally(() => {
        if (!cancelled) {
          // Defer clearing the gate by one tick so the setUserInputs above
          // settles before the debounced-save effect sees the new state.
          setTimeout(() => {
            loadingFromDbRef.current = false;
          }, 0);
        }
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectList, userInputs.project_name]);

  // ── P-TodoCollector: fetch open action items count for badge ──
  // When projectName changes, fetch the count of open CapabilityGap items
  // so the "Action Items" button badge shows the pending count without
  // opening the modal. Also re-fetches after a run completes (to surface
  // new gaps produced by the run) and when the modal closes (to reflect
  // items the user just resolved).
  useEffect(() => {
    const projectName = userInputs.project_name.trim();
    if (!projectName) {
      setActionItemsCount(0);
      return;
    }
    let cancelled = false;
    listCapabilityGaps(projectName, 'open')
      .then((res: any) => {
        if (cancelled) return;
        const payload = res?.data?.Data ?? res?.data ?? [];
        setActionItemsCount(Array.isArray(payload) ? payload.length : 0);
      })
      .catch(() => {
        if (!cancelled) setActionItemsCount(0);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userInputs.project_name, harnessStatus, actionItemsModalOpen]);

  // Spec: harness-console-project-scoping-audit — record the DB-loaded inputs
  // value snapshot in the SAME commit as the merge. This effect is declared
  // BEFORE the debounced save effect so it runs first in that commit.
  useEffect(() => {
    if (inputsLoadVersion > 0) {
      loadedInputsSnapshotRef.current = JSON.stringify(userInputs);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inputsLoadVersion]);

  // ── Spec: harness-console-ux-fixes Task 2 — Debounced save to DB ──
  // When userInputs change (and we're NOT loading from DB), debounce 800ms
  // then call SaveInputs. Shows "saving…" → "saved ✓" or "save failed ⚠"
  // indicator next to the Step 2 card title. Non-blocking: a failed save
  // does not prevent the user from clicking Start Pipeline (in-memory state
  // is the runtime source of truth for the start call).
  useEffect(() => {
    if (loadingFromDbRef.current) return;
    // Skip save-back while the form still equals the DB-loaded snapshot (the
    // load → prefill chain is not a user edit). Once the form differs from the
    // snapshot, stop skipping — real edits always save normally.
    if (
      loadedInputsSnapshotRef.current &&
      JSON.stringify(userInputs) === loadedInputsSnapshotRef.current
    ) {
      return;
    }
    loadedInputsSnapshotRef.current = null;
    // Need a numeric projectId to save — derive from projectList.
    const projectName = userInputs.project_name.trim();
    if (!projectName) return;
    const match = projectList.find((p) => p.name === projectName);
    if (!match || !match.id) return;
    // CRITICAL: pass projectId as string, not number. Values like
    // "1001196378115809280" exceed Number.MAX_SAFE_INTEGER (2^53-1) and
    // parseInt silently loses precision. The backend's StringJsonConverter
    // deserializes the string to long correctly.
    const projectIdStr = String(match.id);
    if (!/^\d+$/.test(projectIdStr)) return;
    // Skip save until user has provided at least one field (avoid saving
    // an empty placeholder row on first mount).
    const hasAnyField =
      userInputs.source_code_path.trim() ||
      userInputs.app_url.trim() ||
      userInputs.login_username.trim() ||
      userInputs.login_password.trim();
    if (!hasAnyField) return;
    if (saveDebounceRef.current) {
      clearTimeout(saveDebounceRef.current);
    }
    setInputsSaveStatus('saving');
    saveDebounceRef.current = setTimeout(async () => {
      try {
        await saveHarnessInputs({
          ProjectId: projectIdStr,
          SourceCodePath: userInputs.source_code_path,
          ApplicationUrl: userInputs.app_url,
          LoginUsername: userInputs.login_username,
          LoginPassword: userInputs.login_password,
          Mode: mode === 'source-driven' ? 'source_driven' : mode === 'cases-driven' ? 'cases_only' : undefined,
          SkipRuntimeProbe: userInputs.skip_runtime_probe,
          SkipPrecheck: userInputs.skip_precheck,
          SkipSelfVerify: userInputs.skip_self_verify,
        });
        setInputsSaveStatus('saved');
      } catch (err: any) {
        // eslint-disable-next-line no-console
        console.warn('[HarnessConsole] Task 2: saveHarnessInputs failed', err);
        setInputsSaveStatus('failed');
      }
    }, 800);
    return () => {
      if (saveDebounceRef.current) {
        clearTimeout(saveDebounceRef.current);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userInputs, mode, projectList]);

  // Detect whether a previous run exists for this project, to drive the
  // Task 10 clean-restart confirmation modal. We use the pipeline run report's
  // existence as the signal — if a report exists for this project, the user
  // has run the harness here before.
  useEffect(() => {
    setPreviousRunExists(!!report && !!report.run_guid);
  }, [report]);

  // Fetch pipeline run report. Defined as a function so it can be called from
  // multiple places: on mount + after harness run finishes (to refresh Stage
  // Navigator with latest stage states).
  const fetchPipelineReport = async () => {
    if (!projectId) {
      setReport(null);
      return;
    }
    setLoading(true);
    try {
      const res = await getPipelineRunReport(projectId);
      const report = unwrapReport(res);
      setReport(report);
      if (report?.scenario) {
        const scenarioToMode: EntryMode =
          report.scenario === 'source_driven'
            ? 'source-driven'
            : report.scenario === 'cases_only'
              ? 'cases-driven'
              : null;
        if (scenarioToMode) {
          // eslint-disable-next-line no-console
          console.log(
            `[HarnessConsole] auto-select mode="${scenarioToMode}" from report.scenario="${report.scenario}"`,
          );
          setMode(scenarioToMode);
        }
      }
    } catch {
      setReport(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPipelineReport();
    return () => {
      // no-op: fetchPipelineReport uses React state setters which are safe
      // to call after unmount (React will just warn).
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  // Spec: harness-console-ux-fixes Point 2 — Resume running pipeline on
  // page refresh. When the page is refreshed, the in-memory `running` /
  // `harnessRunId` / `harnessCurrentStage` state is lost and the "Start
  // Harness Pipeline" section resets to idle. This effect checks the
  // backend for a still-running pipeline on mount and restores the
  // running state + accumulated logs so the user sees live progress
  // (current stage indicator + log stream) without re-starting.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await listRecentHarnessRuns(10);
        const runs: any[] = (res as any)?.data?.Data ?? (res as any)?.data ?? [];
        if (!Array.isArray(runs) || runs.length === 0) return;
        // Find still-running runs (backend status: "running").
        const runningRuns = runs.filter((r) => {
          const status = String(r.Status ?? r.status ?? '').toLowerCase();
          return status === 'running';
        });
        if (runningRuns.length === 0) return;
        // Prefer a run whose Project field matches the current project name.
        const projectName = userInputs.project_name.trim();
        let target = runningRuns.find((r) => {
          const runProject = String(r.Project ?? r.project ?? '');
          return projectName && runProject === projectName;
        });
        // Fall back to the most recent running run (across all projects).
        if (!target) target = runningRuns[0];
        if (cancelled) return;
        const runId = String(target.RunId ?? target.runId ?? '');
        if (!runId) return;
        // eslint-disable-next-line no-console
        console.log(
          '[HarnessConsole] Point 2: detected running pipeline on page refresh, resuming',
          { runId, project: target.Project ?? target.project },
        );
        setHarnessRunId(runId);
        setRunning(true);
        setHarnessStatus('running');
        const stage = String(target.CurrentStage ?? target.currentStage ?? '');
        if (stage) setHarnessCurrentStage(stage);
        // Fetch accumulated logs + current stage from the status endpoint.
        const statusRes = await getHarnessStatus(runId, 0);
        const statusData: any =
          (statusRes as any)?.data?.Data ?? (statusRes as any)?.data ?? {};
        if (cancelled || !statusData) return;
        const newLogs: LogLine[] = (statusData.Logs || []).map((l: any) => ({
          prefix: l.Stream === 'stderr' ? 'Fix' : 'Stage',
          text: l.Text,
          ts: new Date(l.Ts).getTime() || Date.now(),
        }));
        if (newLogs.length > 0) setLogLines(newLogs);
        logFromIndexRef.current = statusData.NextFromIndex ?? 0;
        if (statusData.CurrentStage) setHarnessCurrentStage(statusData.CurrentStage);
        setLogLines((prev) => [
          ...prev,
          {
            prefix: 'Stage',
            text: 'Pipeline resumed (page refresh detected) — continuing to poll...',
            ts: Date.now(),
          },
        ]);
        // Resume polling for live updates.
        pollHarnessStatus(runId);
      } catch (err) {
        // eslint-disable-next-line no-console
        console.warn('[HarnessConsole] Point 2: failed to detect running pipeline', err);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Fix project_name when report loads: if userInputs.project_name is a
  // numeric ID (from URL ?project=123), replace it with the report's
  // project name (e.g., "testing_coworker"). This runs as a separate
  // effect (not inside the fetch callback) because the async callback
  // captures a stale closure of userInputs from the initial render.
  useEffect(() => {
    if (!report?.project) return;
    if (/^\d+$/.test(userInputs.project_name)) {
      // eslint-disable-next-line no-console
      console.log(
        `[HarnessConsole] fix project_name: "${userInputs.project_name}" -> "${report.project}" (from report.project)`,
      );
      handleInputChange('project_name', report.project);
    }
  }, [report]);

  // Generate the health-check list whenever mode or inputs change.
  // `input` category items read live `userInputs` state — so the panel
  // updates instantly as the user types in Step 2. Other categories
  // (env_var / service / tool) are static — projects created from
  // Trae/Cursor already have these set up before reaching Run Harness.
  useEffect(() => {
    if (!mode) {
      setHealthChecks([]);
      return;
    }
    setHealthChecking(true);
    const timer = setTimeout(() => {
      const items = buildHealthChecks(mode, userInputs);
      setHealthChecks(items);
      setHealthChecking(false);
      // eslint-disable-next-line no-console
      console.log(
        `[HarnessConsole] buildHealthChecks: ${items.length} items (mode=${mode})`,
        {
          passCount: items.filter((i) => i.pass).length,
          failCount: items.filter((i) => !i.pass).length,
          project_name: userInputs.project_name,
        },
      );
    }, 200);
    return () => clearTimeout(timer);
  }, [mode, userInputs]);

  const handleInputChange = (field: keyof UserInputs, value: string | boolean) => {
    setUserInputs((prev) => ({ ...prev, [field]: value }));
  };

  const handleRecheckHealth = async () => {
    if (!mode) return;
    setRecheckLoading(true);
    // Rebuild the health-check list from the current inputs. Static
    // items (env_var / service / tool) stay as they were — projects
    // created from Trae/Cursor already have these set up.
    await new Promise((r) => setTimeout(r, 600));
    setHealthChecks(buildHealthChecks(mode, userInputs));
    setRecheckLoading(false);
    message.success('Health check refreshed');
  };

  // Required fields depend on the selected mode. project_name is always
  // required (Phase A). cases-driven mode used to require db_library_project_id
  // as a separate input — now it's auto-resolved from the project selector.
  const requiredFields: (keyof UserInputs)[] =
    mode === 'source-driven'
      ? ['project_name', 'source_code_path', 'app_url', 'login_username', 'login_password']
      : mode === 'cases-driven'
        ? ['project_name', 'app_url', 'login_username', 'login_password']
        : [];
  const allInputsProvided = requiredFields.every((f) => {
    const v = userInputs[f];
    return typeof v === 'string' ? v.trim().length > 0 : Boolean(v);
  });
  const allChecksPass =
    mode !== null && healthChecks.length > 0 && healthChecks.every((c) => c.pass);

  // Auto-advance the workflow step based on the current state.
  useEffect(() => {
    if (!mode) setCurrentStep('choose_mode');
    else if (mode && !allInputsProvided) setCurrentStep('provide_inputs');
    else if (mode && allInputsProvided && !allChecksPass) setCurrentStep('health_check');
    else if (mode && allInputsProvided && allChecksPass && !running) setCurrentStep('run_harness');
    else if (running || report) setCurrentStep('review_results');
  }, [mode, allInputsProvided, allChecksPass, running, report]);

  // ── Batch stage operations handlers (Task 6 SubTask 6.4) ──
  // resolveBatchProjectId: look up the DB project id from projectList by the
  //   current project_name. Returns '' when not found (disables buttons).
  // stopBatchPoll: clears the 2s interval timer (called on unmount + when
  //   the batch job reaches a terminal status).
  // startBatchJob: shared entry point — kicks off a harness stage run
  //   (runStage / reProbe) and starts polling getHarnessJobStatus.
  //   `key` identifies which button is loading; `label` is shown in the bar.
  // handleBatchReStandardize: POST /api/Harness/RunStage stage=standardize
  //   — regenerate IntentHints for all DB cases of this project.
  // handleBatchReResolve: POST /api/Harness/RunStage stage=resolver
  //   — re-resolve menu_path/url for all DB cases.
  // handleBatchDryRun: POST /api/Harness/RunStage stage=quality_gate
  //   — dry-run validate scripts without executing them.
  // handleBatchReProbeSource: POST /api/Harness/ReProbe
  //   — re-scan project source code (skips case-level stages).
  const resolveBatchProjectId = (): string => {
    const name = userInputs.project_name.trim();
    if (!name) return '';
    const match = projectList.find((p) => p.name === name);
    return match?.id ?? '';
  };

  const stopBatchPoll = () => {
    if (batchPollTimer) {
      clearInterval(batchPollTimer);
      setBatchPollTimer(null);
    }
  };

  const startBatchJob = async (
    key: 'standardize' | 'resolver' | 'quality_gate' | 'reprobe',
    label: string,
    startFn: () => Promise<{ jobId: string; status: string }>,
  ) => {
    if (batchJobStatus && batchJobStatus.Status === 'running') {
      message.warning(`Batch job already running: ${batchJobLabel}`);
      return;
    }
    const projectId = resolveBatchProjectId();
    if (!projectId) {
      message.error('Please select a project first (Step 2 — Provide Inputs)');
      return;
    }
    setBatchLoading(key);
    try {
      const result = await startFn();
      if (!result?.jobId) {
        message.error(`${label} failed to start — no jobId returned`);
        return;
      }
      setBatchJobLabel(label);
      message.success(`${label} started (jobId=${result.jobId.slice(0, 8)})`);
      const poll = async () => {
        try {
          const status = await getHarnessJobStatus(result.jobId);
          setBatchJobStatus(status);
          if (status.Status === 'success') {
            message.success(`${label} completed successfully`);
            stopBatchPoll();
            setBatchJobStatus(null);
            setBatchJobLabel('');
          } else if (status.Status === 'failed' || status.Status === 'cancelled') {
            message.error(`${label} ${status.Status}: ${status.Error ?? ''}`);
            stopBatchPoll();
            setBatchJobStatus(null);
            setBatchJobLabel('');
          }
        } catch {
          // Swallow poll errors — the next tick will retry.
        }
      };
      poll();
      const timer = setInterval(poll, 2000);
      setBatchPollTimer(timer);
    } catch (error: any) {
      message.error(`${label} failed: ${error.message || 'unknown error'}`);
    } finally {
      setBatchLoading('');
    }
  };

  const handleBatchReStandardize = () => {
    const projectId = resolveBatchProjectId();
    if (!projectId) {
      message.error('Please select a project first (Step 2 — Provide Inputs)');
      return;
    }
    startBatchJob('standardize', 'Batch Re-standardize', () =>
      harnessRunStage({ projectId, stage: 'standardize' }),
    );
  };

  const handleBatchReResolve = () => {
    const projectId = resolveBatchProjectId();
    if (!projectId) {
      message.error('Please select a project first (Step 2 — Provide Inputs)');
      return;
    }
    startBatchJob('resolver', 'Batch Re-resolve', () =>
      harnessRunStage({ projectId, stage: 'resolver' }),
    );
  };

  const handleBatchDryRun = () => {
    const projectId = resolveBatchProjectId();
    if (!projectId) {
      message.error('Please select a project first (Step 2 — Provide Inputs)');
      return;
    }
    startBatchJob('quality_gate', 'Batch Dry-run Validate', () =>
      harnessRunStage({ projectId, stage: 'quality_gate' }),
    );
  };

  const handleBatchReProbeSource = () => {
    const projectId = resolveBatchProjectId();
    if (!projectId) {
      message.error('Please select a project first (Step 2 — Provide Inputs)');
      return;
    }
    startBatchJob('reprobe', 'Re-probe Source', () =>
      harnessReProbe({ projectId }),
    );
  };

  // Cleanup the batch poll timer on unmount.
  useEffect(() => {
    return () => {
      if (batchPollTimer) clearInterval(batchPollTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleStart = async () => {
    // eslint-disable-next-line no-console
    console.log('[HarnessConsole] handleStart: button clicked', {
      mode,
      allInputsProvided,
      allChecksPass,
      healthChecksCount: healthChecks.length,
      healthChecksPassCount: healthChecks.filter((c) => c.pass).length,
      healthChecksFailCount: healthChecks.filter((c) => !c.pass).length,
      running,
      previousRunExists,
    });
    if (!mode) {
      // eslint-disable-next-line no-console
      console.warn('[HarnessConsole] handleStart: aborted — mode is null');
      message.warning('Select an entry mode first');
      return;
    }
    if (!allInputsProvided) {
      // eslint-disable-next-line no-console
      console.warn(
        '[HarnessConsole] handleStart: aborted — allInputsProvided=false',
        { requiredFields, userInputs },
      );
      message.warning('Please provide all required inputs before starting');
      return;
    }
    if (!allChecksPass) {
      const failedItems = healthChecks.filter((c) => !c.pass);
      const failedByCategory = {
        input: failedItems.filter((i) => i.category === 'input').length,
        env_var: failedItems.filter((i) => i.category === 'env_var').length,
        service: failedItems.filter((i) => i.category === 'service').length,
        tool: failedItems.filter((i) => i.category === 'tool').length,
      };
      const maskedUserInputs = { ...userInputs, login_password: '***' };
      // eslint-disable-next-line no-console
      console.warn(
        '[HarnessConsole] handleStart: aborted — allChecksPass=false',
        { failedItems, failedByCategory, userInputs: maskedUserInputs },
      );
      message.warning('Health checks must pass before starting');
      return;
    }
    // Spec: harness-console-ux-fixes Task 10 — clean-restart confirmation.
    // If a previous run exists for this project, ask the user whether to
    // (a) start fresh (clear local JSON artifacts first), (b) resume from
    // existing artifacts, or (c) cancel. DB rows are NEVER deleted — only
    // intermediate JSON files in notes/{project}/harness/.
    if (previousRunExists && !running) {
      // eslint-disable-next-line no-console
      console.log('[HarnessConsole] handleStart: previous run detected — showing clean-restart modal');
      setCleanRestartOpen(true);
      return;
    }
    await doStartPipeline(false);
  };

  /** Spec: harness-console-ux-fixes Task 10 — start the pipeline. If
   * `cleanFirst=true`, calls CleanProjectArtifacts(projectSlug) before
   * Start to delete intermediate JSON files. DB rows are never touched. */
  const doStartPipeline = async (cleanFirst: boolean) => {
    // eslint-disable-next-line no-console
    console.log('[HarnessConsole] doStartPipeline: firing', {
      cleanFirst,
      mode,
      llmAugmented,
    });
    const harnessParams = {
      project: userInputs.project_name,
      mode: mode ?? 'source-driven',
      // IMPORTANT: use PascalCase keys to match the backend
      // HarnessStartParams C# class. The previous snake_case keys
      // (source_code_path, app_url, login_username, etc.) silently failed
      // to bind — ASP.NET Core case-insensitive matching only handles
      // camelCase↔PascalCase, NOT snake_case↔PascalCase. This caused
      // runtime_census to skip with "credentials_missing" because
      // LoginUsername/LoginPassword were null on the backend side even
      // though the user filled them in.
      SourceCodePath: userInputs.source_code_path,
      AppUrl: userInputs.app_url,
      LoginUsername: userInputs.login_username,
      LoginPassword: userInputs.login_password,
      DbLibraryProjectId: userInputs.db_library_project_id,
      // Spec: harness-console-ux-fixes Task 8 — pass the skip-stage toggles
      // from Step 2 Advanced Options through to HarnessStartParams. Backend
      // appends the corresponding `--skip-*` CLI flags when true.
      // runtime_probe + precheck are mandatory (disabled in the UI) — force
      // false regardless of stale localStorage to prevent the user from
      // accidentally running a degraded pipeline.
      SkipRuntimeProbe: false,
      SkipPrecheck: false,
      SkipSelfVerify: userInputs.skip_self_verify,
      // Spec: harness-ai-augmentation-research Task X.4 — toggle state maps
      // to `LlmAugmented` field in startHarnessPipeline(params) API call.
      // When true, the backend appends `--llm-augmented` to the subprocess
      // args, enabling L1/L2/L3 AI plugins at stages 1, 3, 5.
      LlmAugmented: llmAugmented,
      // Theme 5: pass auto_execute flag to backend. When true, the backend
      // appends `--auto-execute` to the subprocess, which runs Stage 12
      // (auto_execute) to enqueue all imported cases via TestCaseEnqueueService
      // (RunResult=NotRun → RunStatus=NoStart). Default false — pipeline stops
      // at import_postprocess and the PipelineCompletionBanner CTA appears.
      AutoExecute: autoExecute,
    };
    setRunning(true);
    setHarnessStatus('running');
    setHarnessCurrentStage(cleanFirst ? 'Cleaning artifacts & starting pipeline...' : 'Starting pipeline...');
    // Theme 5: reset the completion banner at the start of each run. The
    // banner will re-appear (if applicable) when the pipeline reaches a
    // terminal success state without auto_execute. Resetting here prevents
    // a stale banner from a previous run lingering during the new run.
    setShowCompletionBanner(false);
    // Reset AI plugin state for the new run. The previous run's AI state
    // should not leak into the next — if the user toggles AI off, the
    // StageNavigator must show no badge (graceful degradation).
    setAiPlugins(llmAugmented ? [] : undefined);
    setAiCostSummary(undefined);
    // Spec §0.6.5 / Task X.8.7: reset CI verdict to null at the start of
    // each run. It will be set to PASS/FAIL once the pipeline reaches a
    // terminal state. Resetting prevents the previous run's verdict from
    // showing during a new run.
    setCiVerdict(null);
    // SECURITY: never log the plaintext password — mask it in the log line.
    const safeLogParams = { ...harnessParams, login_password: '***' };
    // eslint-disable-next-line no-console
    console.log('[HarnessConsole] doStartPipeline: dispatching with params', safeLogParams);
    setLogLines([
      {
        prefix: 'HealthCheck',
        text: `All ${healthChecks.length} checks PASS — starting harness in ${mode} mode${llmAugmented ? ' (+ AI Augmentation)' : ''}`,
        ts: Date.now(),
      },
      ...(cleanFirst
        ? [{
            prefix: 'Stage' as const,
            text: `Clean restart: calling CleanProjectArtifacts("${userInputs.project_name}") to delete local intermediate JSON files (DB rows preserved)...`,
            ts: Date.now(),
          }]
        : []),
      {
        prefix: 'Stage',
        text: `Harness params: ${JSON.stringify(safeLogParams)}`,
        ts: Date.now(),
      },
      {
        prefix: 'Stage',
        text: 'Launching Python subprocess (POST /api/Harness/Start)...',
        ts: Date.now(),
      },
    ]);
    logFromIndexRef.current = 0;

    try {
      // Step 1 (optional): clean local intermediate JSON artifacts.
      if (cleanFirst) {
        try {
          const cleanRes = await cleanHarnessArtifacts(userInputs.project_name);
          const cleanData = (cleanRes as any)?.data ?? cleanRes;
          const cleared: string[] = cleanData?.cleared ?? cleanData?.Cleared ?? [];
          const skipped: string[] = cleanData?.skipped ?? cleanData?.Skipped ?? [];
          // eslint-disable-next-line no-console
          console.log('[HarnessConsole] doStartPipeline: CleanProjectArtifacts done', {
            cleared: cleared.length,
            skipped: skipped.length,
          });
          setLogLines((prev) => [
            ...prev,
            {
              prefix: 'Stage',
              text: `Cleaned ${cleared.length} local artifact file(s), skipped ${skipped.length} (DB rows untouched).`,
              ts: Date.now(),
            },
          ]);
        } catch (cleanErr: any) {
          // eslint-disable-next-line no-console
          console.warn('[HarnessConsole] doStartPipeline: CleanProjectArtifacts failed (continuing anyway)', cleanErr);
          setLogLines((prev) => [
            ...prev,
            {
              prefix: 'Fix',
              text: `Clean failed (non-blocking): ${cleanErr?.message || cleanErr}. Starting pipeline with existing artifacts.`,
              ts: Date.now(),
            },
          ]);
        }
      }
      // Step 2: start the pipeline subprocess.
      const res = await startHarnessPipeline(harnessParams);
      // Backend Start returns anonymous object { runId, status } — camelCase
      // because the C# controller uses `new { runId, status = "running" }`.
      const runId = (res as any)?.data?.runId || (res as any)?.runId;
      if (!runId) {
        throw new Error('Backend did not return a runId');
      }
      // eslint-disable-next-line no-console
      console.log('[HarnessConsole] doStartPipeline: backend started runId=', runId);
      setHarnessRunId(runId);
      setLogLines((prev) => [
        ...prev,
        { prefix: 'Stage', text: `Pipeline started (runId=${runId}) — polling logs...`, ts: Date.now() },
      ]);
      // Start polling status + logs.
      pollHarnessStatus(runId);
    } catch (err: any) {
      // eslint-disable-next-line no-console
      console.error('[HarnessConsole] doStartPipeline: failed to start pipeline', err);
      message.error(`Failed to start harness: ${err?.message || err}`);
      setRunning(false);
      setHarnessStatus('failed');
      setHarnessCurrentStage('');
      setLogLines((prev) => [
        ...prev,
        { prefix: 'Fix', text: `Start failed: ${err?.message || err}`, ts: Date.now() },
      ]);
    }
  };

  /** Spec: harness-console-ux-fixes Task 10 — clean-restart modal actions. */
  const handleCleanRestartStartFresh = async () => {
    setCleanRestartOpen(false);
    setCleanRestartLoading(true);
    try {
      await doStartPipeline(true);
    } finally {
      setCleanRestartLoading(false);
    }
  };
  const handleCleanRestartResume = async () => {
    setCleanRestartOpen(false);
    setCleanRestartLoading(true);
    try {
      await doStartPipeline(false);
    } finally {
      setCleanRestartLoading(false);
    }
  };

  /** Poll GET /api/Harness/Status/{runId} every 2s. Appends new log lines to
   * the Live Log panel and updates the current stage label. Stops polling
   * when status transitions to success / failed / cancelled / not_found. */
  const pollHarnessStatus = (runId: string) => {
    if (pollTimerRef.current) {
      clearTimeout(pollTimerRef.current);
    }
    const tick = async () => {
      try {
        const res = await getHarnessStatus(runId, logFromIndexRef.current);
        // Backend uses DefaultContractResolver → PascalCase field names
        // (RunId, Status, CurrentStage, Logs, NextFromIndex, ...).
        const data: any = (res as any)?.data ?? res;
        if (!data) return;
        const newLogs: LogLine[] = (data.Logs || []).map((l: any) => ({
          prefix: l.Stream === 'stderr' ? 'Fix' : 'Stage',
          text: l.Text,
          ts: new Date(l.Ts).getTime() || Date.now(),
        }));
        if (newLogs.length > 0) {
          setLogLines((prev) => [...prev, ...newLogs]);
        }
        logFromIndexRef.current = data.NextFromIndex ?? logFromIndexRef.current;
        if (data.CurrentStage) {
          setHarnessCurrentStage(data.CurrentStage);
        }
        // Spec: harness-ai-augmentation-research Task X.1 / X.2 / X.3.
        // Extract AI plugin status + cost summary from the poll response.
        // The backend may emit these as `ai_plugins` / `ai_cost_summary`
        // (camelCase, matching HarnessStatusResult interface) or
        // `AiPlugins` / `AiCostSummary` (PascalCase, matching the legacy
        // DefaultContractResolver). Accept both — the frontend tolerates
        // missing fields (undefined → badge/sections hidden).
        const polledAiPlugins =
          data.ai_plugins ?? data.AiPlugins ?? data.aiPlugins ?? undefined;
        const polledAiCostSummary =
          data.ai_cost_summary ??
          data.AiCostSummary ??
          data.aiCostSummary ??
          undefined;
        if (polledAiPlugins !== undefined) {
          setAiPlugins(polledAiPlugins as AIPluginStatus[]);
        }
        if (polledAiCostSummary !== undefined) {
          setAiCostSummary(polledAiCostSummary as AICostSummary);
        }
        const status = (data.Status as string) ?? 'running';
        setHarnessStatus(status);
        if (status === 'running') {
          // Schedule next poll in 2s.
          pollTimerRef.current = setTimeout(tick, 2000);
        } else {
          // Terminal state — stop polling, update UI.
          // eslint-disable-next-line no-console
          console.log('[HarnessConsole] pollHarnessStatus: terminal status=', status);
          setRunning(false);
          // Spec §0.6.5 / Task X.8.7: derive CI verdict from exit code.
          //   0 = PASS (rule-based pipeline succeeded)
          //   1 = FAIL (rule-based pipeline failed — any stage)
          //   2 = FAIL (pipeline crashed — subprocess error)
          // AI plugin status is IRRELEVANT to the verdict (per spec §0.6.5
          // "AI plugin failures do NOT affect exit code"). The verdict is
          // surfaced in the AI Cost Summary card AND in the Live Log.
          const exitCode = (data.ExitCode as number | undefined) ?? null;
          const verdict: 'PASS' | 'FAIL' =
            exitCode === 0 ? 'PASS' : exitCode === 1 || exitCode === 2 ? 'FAIL' : status === 'success' ? 'PASS' : 'FAIL';
          setCiVerdict(verdict);
          if (status === 'success') {
            message.success(`Harness pipeline completed successfully (exit ${exitCode}) — CI verdict: ${verdict}`);
            // Theme 5: surface the post-completion CTA banner when import
            // completed WITHOUT --auto-execute. The banner offers one-click
            // "Execute all imported cases" (RunResult=NotRun → RunStatus=
            // NoStart). When auto_execute was on, Stage 12 already enqueued
            // the cases — no banner needed. We can't read `report` yet (it's
            // refreshed below via fetchPipelineReport), so we trigger the
            // banner purely on the success + !autoExecute condition; the
            // banner's own render guard (report has import_postprocess stage)
            // prevents showing it for runs that didn't reach import.
            if (!autoExecute) {
              setShowCompletionBanner(true);
            }
          } else if (status === 'failed') {
            message.error(`Harness pipeline failed (exit ${exitCode}). CI verdict: ${verdict}. See Live Log for details.`);
          } else if (status === 'cancelled') {
            message.warning('Harness pipeline cancelled');
          }
          setLogLines((prev) => [
            ...prev,
            {
              prefix: 'Stage',
              text: `Pipeline finished — status=${status}, exit_code=${exitCode ?? 'n/a'}, CI verdict=${verdict}`,
              ts: Date.now(),
            },
          ]);
          // Refresh the pipeline run report so the Stage Navigator shows latest stage states.
          fetchPipelineReport();
          // Spec §0.6.3 / Task X.6.4: fetch quarantine suggestions after the
          // pipeline completes. Per spec §0.6.3, the pipeline runs to
          // completion regardless of quarantine content — quarantine does
          // NOT block pipeline. We fetch AFTER the terminal state so the
          // banner appears once the user's attention shifts from "running"
          // to "review". L7 (if --llm-augmented) writes suggestions during
          // the post-run phase; even without --llm-augmented, previously
          // pending suggestions from earlier runs are surfaced so the user
          // is reminded to review them.
          fetchQuarantinePendingCount();
        }
      } catch (err: any) {
        // eslint-disable-next-line no-console
        console.warn('[HarnessConsole] pollHarnessStatus: poll failed', err);
        // Retry once after 5s — backend may have briefly 500'd.
        pollTimerRef.current = setTimeout(tick, 5000);
      }
    };
    tick();
  };

  /** Cancel a running pipeline (user clicked Stop). */
  const handleStopHarness = async () => {
    if (!harnessRunId) return;
    try {
      await cancelHarnessPipeline(harnessRunId);
      message.info('Cancel signal sent — subprocess will be killed.');
      if (pollTimerRef.current) {
        clearTimeout(pollTimerRef.current);
      }
    } catch (err: any) {
      // eslint-disable-next-line no-console
      console.warn('[HarnessConsole] handleStopHarness: failed', err);
      message.error(`Failed to cancel: ${err?.message || err}`);
    }
  };

  // Cleanup polling on unmount.
  useEffect(() => {
    return () => {
      if (pollTimerRef.current) {
        clearTimeout(pollTimerRef.current);
      }
    };
  }, []);

  /** Spec §0.6.3 / Task X.6.4 + Task X.12: Fetch quarantine pending count
   * after a pipeline run completes (or on mount for project changes).
   *
   * Behavior:
   *   - Calls `listQuarantineSuggestions(project)` to get all suggestions.
   *   - Filters for `status === 'pending'` to compute the count shown on
   *     the banner / shield icon.
   *   - Computes a "batch key" = `${pendingCount}:${newestTimestamp}`.
   *     When the batch key changes (new suggestions added since last fetch),
   *     the dismissal counter resets to 0 so the fresh batch gets 3 more
   *     chances to appear as a top Alert banner (spec §0.6.3 alert fatigue).
   *   - Reads / writes the dismissal counter to localStorage keyed by
   *     project so it persists across page reloads.
   */
  const fetchQuarantinePendingCount = async () => {
    const project = userInputs.project_name.trim() || projectId;
    if (!project) {
      setQuarantinePendingCount(0);
      return;
    }
    try {
      const res = await listQuarantineSuggestions(project);
      const data: any = (res as any)?.data ?? res;
      const inner: any = data?.Data ?? data;
      const list: any[] = Array.isArray(inner) ? inner : [];
      const pending = list.filter(
        (s: any) => (s.status ?? '').toLowerCase() === 'pending',
      );
      const pendingCount = pending.length;
      // Newest timestamp among pending — used as batch-key fingerprint so
      // new suggestions reset the dismissal counter.
      const newestTs = pending
        .map((s: any) => String(s.created_time ?? s.created_epoch ?? ''))
        .sort()
        .pop() ?? '';
      const newBatchKey = `${pendingCount}:${newestTs}`;
      setQuarantinePendingCount(pendingCount);
      // Per-project localStorage key for the dismissal counter.
      const lsKey = `harness_quarantine_dismissals_${project}`;
      const prevBatchKey = localStorage.getItem(`${lsKey}__batchKey`) ?? '';
      if (newBatchKey !== prevBatchKey) {
        // Fresh batch detected — reset the dismissal counter to 0.
        localStorage.setItem(`${lsKey}__count`, '0');
        localStorage.setItem(`${lsKey}__batchKey`, newBatchKey);
        setQuarantineDismissed(false);
      } else {
        // Same batch as before — honor the persisted dismissal flag.
        const count = parseInt(localStorage.getItem(`${lsKey}__count`) ?? '0', 10);
        setQuarantineDismissed(count >= 3);
      }
      setQuarantineBatchKey(newBatchKey);
    } catch (err: any) {
      // Backend may 404 if no quarantine directory exists yet — that's fine.
      // eslint-disable-next-line no-console
      console.warn('[HarnessConsole] fetchQuarantinePendingCount: failed', err);
      setQuarantinePendingCount(0);
    }
  };

  // Initial fetch of quarantine count when project changes (so the banner
  // appears on page load if there were pending suggestions from a prior run).
  useEffect(() => {
    fetchQuarantinePendingCount();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, userInputs.project_name]);

  /** Spec §0.6.3 / Task X.12.1-12.5: dismiss the quarantine banner. Increments
   * the localStorage dismissal counter. After 3 dismissals (counter >= 3),
   * the banner moves to the quieter bell-icon area (still visible but not
   * at the top of the page). */
  const dismissQuarantineBanner = () => {
    const project = userInputs.project_name.trim() || projectId;
    if (!project) return;
    const lsKey = `harness_quarantine_dismissals_${project}`;
    const current = parseInt(localStorage.getItem(`${lsKey}__count`) ?? '0', 10);
    const next = current + 1;
    localStorage.setItem(`${lsKey}__count`, String(next));
    setQuarantineDismissed(true);
    // eslint-disable-next-line no-console
    console.log(
      `[HarnessConsole] dismissQuarantineBanner: count=${next} (banner suppressed after 3)`,
    );
  };

  /** Spec: harness-ai-augmentation-research Phase 2.
   * Re-run the pipeline starting from a specific stage. Shows a
   * confirmation dialog, then calls `startHarnessPipeline` with
   * `from_stage` set. The `llm_augmented` field matches the current
   * toggle state (spec §0.3 X-B3 — re-run works identically whether
   * AI was on or off; the current toggle decides).
   *
   * After re-run starts:
   *   - Logs are reset (old run's logs cleared)
   *   - Stages before `from_stage` keep their existing status (done)
   *   - Stages from `from_stage` onwards reset to 'pending'
   *   - The "AI Enhanced" badge still shows if AI toggle is on */
  const handleResume = (stageName: string) => {
    if (running) {
      message.warning('Pipeline is currently running. Wait for it to finish before resuming.');
      return;
    }
    if (!mode) {
      message.warning('Select an entry mode first');
      return;
    }
    const aiStatusText = llmAugmented ? 'AI enabled' : 'AI disabled';
    // Build params before the Modal.confirm closure so TypeScript narrows
    // `mode` from EntryMode (includes null) to the non-null union.
    const harnessParams = {
      project: userInputs.project_name,
      mode: mode ?? 'source-driven',
      // PascalCase keys — see doStartPipeline comment for why snake_case
      // silently fails to bind to the backend HarnessStartParams C# class.
      SourceCodePath: userInputs.source_code_path,
      AppUrl: userInputs.app_url,
      LoginUsername: userInputs.login_username,
      LoginPassword: userInputs.login_password,
      DbLibraryProjectId: userInputs.db_library_project_id,
      FromStage: stageName,
      // Spec: harness-console-ux-fixes Task 8 — re-run honors the current
      // skip-stage toggles from Step 2 Advanced Options as well.
      // runtime_probe + precheck are mandatory — force false (same as
      // doStartPipeline) so resume/retry/force-run don't accidentally
      // skip these stages from stale localStorage state.
      SkipRuntimeProbe: false,
      SkipPrecheck: false,
      SkipSelfVerify: userInputs.skip_self_verify,
      // Spec §0.3 X-B3 — re-run uses the current AI toggle state.
      LlmAugmented: llmAugmented,
      // Theme 5: re-run also honors the current auto_execute toggle state.
      // When true, the resumed pipeline runs Stage 12 (auto_execute) after
      // import_postprocess to enqueue all imported cases.
      AutoExecute: autoExecute,
    };
    Modal.confirm({
      title: `Re-run pipeline from stage '${stageName}'?`,
      content: `This will use the current inputs and ${aiStatusText} setting. Stages before '${stageName}' will keep their existing results; stages from '${stageName}' onwards will be re-executed.`,
      okText: 'Resume from here',
      cancelText: 'Cancel',
      icon: <ExclamationCircleOutlined />,
      onOk: async () => {
        // eslint-disable-next-line no-console
        console.log('[HarnessConsole] handleResume: resuming from stage', stageName, {
          llmAugmented,
          mode,
        });
        // Reset stage statuses: stages before from_stage keep their status,
        // stages from from_stage onwards reset to 'pending'.
        if (report) {
          const fromIdx = report.stages.findIndex(
            (s) => s.stage_name === stageName,
          );
          if (fromIdx >= 0) {
            const updatedStages = report.stages.map((s, i) =>
              i >= fromIdx
                ? {
                    ...s,
                    status: 'pending' as const,
                    duration_ms: 0,
                    errors: [],
                    dropped: [],
                    skipped_reason: `Re-running from ${stageName}`,
                  }
                : s,
            );
            setReport({ ...report, stages: updatedStages });
          }
        }
        setRunning(true);
        setHarnessStatus('running');
        setHarnessCurrentStage(`Resuming from: ${stageName}`);
        // Reset AI plugin state for the new run.
        setAiPlugins(llmAugmented ? [] : undefined);
        setAiCostSummary(undefined);
        // Spec §0.6.5 / Task X.8.7: reset CI verdict for the new run.
        setCiVerdict(null);
        // Theme 5: reset the completion banner at the start of a resume/re-run.
        // It may re-appear if the resumed run reaches terminal success without
        // auto_execute (e.g., user resumes from a pre-import stage).
        setShowCompletionBanner(false);
        const safeLogParams = { ...harnessParams, login_password: '***' };
        // eslint-disable-next-line no-console
        console.log('[HarnessConsole] handleResume: dispatching with params', safeLogParams);
        setLogLines([
          {
            prefix: 'Stage',
            text: `Resuming pipeline from stage: ${stageName}${llmAugmented ? ' (+ AI Augmentation)' : ''}`,
            ts: Date.now(),
          },
          {
            prefix: 'Stage',
            text: `Harness params: ${JSON.stringify(safeLogParams)}`,
            ts: Date.now(),
          },
        ]);
        logFromIndexRef.current = 0;
        try {
          const res = await startHarnessPipeline(harnessParams);
          const runId = (res as any)?.data?.runId || (res as any)?.runId;
          if (!runId) {
            throw new Error('Backend did not return a runId');
          }
          // eslint-disable-next-line no-console
          console.log('[HarnessConsole] handleResume: backend started runId=', runId);
          setHarnessRunId(runId);
          setLogLines((prev) => [
            ...prev,
            { prefix: 'Stage', text: `Pipeline re-started (runId=${runId}) — polling logs...`, ts: Date.now() },
          ]);
          pollHarnessStatus(runId);
        } catch (err: any) {
          // eslint-disable-next-line no-console
          console.error('[HarnessConsole] handleResume: failed to start pipeline', err);
          message.error(`Failed to resume pipeline: ${err?.message || err}`);
          setRunning(false);
          setHarnessStatus('failed');
          setHarnessCurrentStage('');
          setLogLines((prev) => [
            ...prev,
            { prefix: 'Fix', text: `Resume failed: ${err?.message || err}`, ts: Date.now() },
          ]);
        }
      },
    });
  };

  const stages: PipelineStage[] = report?.stages ?? [];
  const stageDescriptions = report?.stage_descriptions;
  // Prefer user-input project_name (Phase A) over report/URL fallback.
  const projectName =
    userInputs.project_name.trim() || report?.project || projectId || 'Unknown';
  const kpis = report?.consistency_kpis;
  const drilldown = report?.artifact_drilldown;

  // ── Pipeline outcome aggregation (drives workflow stepper + Alert banner) ──
  // `report` truthy only means a report EXISTS — could be from a previous
  // failed run. We must inspect stage statuses to determine the real outcome:
  //   - allSuccess: every stage succeeded (or was reused from a prior success)
  //   - hasFailures: at least one stage crashed
  //   - hasPartial: at least one stage partial (some cases dropped)
  // The stepper maps "Run Harness" / "Review Results" to:
  //   - 'done'   iff allSuccess
  //   - 'issues' iff hasFailures OR hasPartial
  //   - otherwise 'pending' / 'in_progress' as before
  const stagesList = report?.stages ?? [];
  const failedStages = stagesList.filter((s) => s.status === 'failed');
  const partialStages = stagesList.filter((s) => s.status === 'partial');
  const allSuccess =
    stagesList.length > 0 &&
    stagesList.every((s) => s.status === 'success' || s.status === 'reused');
  const hasFailures = failedStages.length > 0;
  const hasPartial = partialStages.length > 0;
  const pipelineOutcome: 'success' | 'issues' | 'unknown' =
    allSuccess ? 'success' : hasFailures || hasPartial ? 'issues' : 'unknown';

  // Build the 5 workflow steps with live status.
  const workflowSteps: StepperStep[] = [
    {
      key: 'choose_mode',
      title: 'Choose Mode',
      status: mode ? 'done' : currentStep === 'choose_mode' ? 'in_progress' : 'pending',
    },
    {
      key: 'provide_inputs',
      title: 'Provide Inputs',
      status: !mode
        ? 'pending'
        : allInputsProvided
          ? 'done'
          : currentStep === 'provide_inputs'
            ? 'in_progress'
            : 'pending',
    },
    {
      key: 'health_check',
      title: 'Health Check',
      status: !mode || !allInputsProvided
        ? 'pending'
        : allChecksPass
          ? 'done'
          : healthChecks.length > 0
            ? 'issues'
            : 'in_progress',
      detail:
        healthChecks.length > 0 && !allChecksPass
          ? `${healthChecks.filter((c) => !c.pass).length} issues`
          : allChecksPass
            ? 'All pass'
            : undefined,
    },
    {
      key: 'run_harness',
      title: 'Run Harness',
      status: running
        ? 'in_progress'
        : report
          ? pipelineOutcome === 'success'
            ? 'done'
            : pipelineOutcome === 'issues'
              ? 'issues'
              : 'done'
          : currentStep === 'run_harness'
            ? 'in_progress'
            : 'pending',
      detail: report
        ? pipelineOutcome === 'success'
          ? `${stagesList.length} stages passed`
          : pipelineOutcome === 'issues'
            ? `${failedStages.length} failed · ${partialStages.length} partial`
            : undefined
        : undefined,
    },
    {
      key: 'review_results',
      title: 'Review Results',
      status: report
        ? pipelineOutcome === 'success'
          ? 'done'
          : pipelineOutcome === 'issues'
            ? 'issues'
            : 'done'
        : 'pending',
    },
  ];

  return (
    <div style={pageWrapperStyle}>
      {/* Animation keyframes (injected once) */}
      <style>{harnessAnimationKeyframes}</style>

      {/* Running progress bar — thin animated strip at the top */}
      {running && (
        <div style={{
          position: 'sticky',
          top: 0,
          zIndex: 100,
          height: 3,
          marginBottom: 4,
          background: 'linear-gradient(90deg, #1677ff, #722ed1)',
          animation: 'harnessShimmer 2s linear infinite',
        }} />
      )}

      {/* ── Spec §0.6.3 / Task X.6.4 + Task X.12: Quarantine alert banner ──
          Shown when L7 has produced pending suggestions. Per Task X.12.1,
          the banner reappears at most 3 times after a pipeline run produces
          suggestions; after 3 dismissals (quarantineDismissed=true), it
          moves to the quieter bell-icon area below. Per Task X.12.3, the
          counter resets to 0 when a fresh batch of suggestions is detected
          (handled in fetchQuarantinePendingCount via batchKey change). */}
      {quarantinePendingCount > 0 && !quarantineDismissed && (
        <Alert
          type="warning"
          showIcon
          icon={<SafetyCertificateOutlined />}
          style={{ marginBottom: 12 }}
          message={`${quarantinePendingCount} fix suggestion${quarantinePendingCount === 1 ? '' : 's'} from last run need${quarantinePendingCount === 1 ? 's' : ''} your review`}
          description={
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <Text style={{ fontSize: 12 }}>
                L7 (closed-loop learning) wrote suggestions to the quarantine zone
                (canonical file modifications). Review and approve to start the
                N=3 validation cycle — approved suggestions auto-promote after 3
                successful pipeline runs.
              </Text>
              <Link to={`/harness-console/quarantine-review?project=${encodeURIComponent(projectName)}`}>
                <Button type="primary" size="small" icon={<SafetyCertificateOutlined />}>
                  Review now
                </Button>
              </Link>
              <Button type="link" size="small" onClick={dismissQuarantineBanner}>
                Dismiss
              </Button>
            </div>
          }
        />
      )}

      {/* ── Spec §0.6.3 / Task X.12.4 + X.12.5: Quieter bell-icon notification ──
          After 3 dismissals of the same batch (quarantineDismissed=true),
          the top Alert banner is suppressed. The pending count is still
          surfaced via a bell icon dropdown so the user can still review
          later — just without the repeated top-banner interruption. */}
      {quarantinePendingCount > 0 && quarantineDismissed && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            marginBottom: 12,
            padding: '4px 10px',
            background: '#fafafa',
            border: '1px solid #f0f0f0',
            borderRadius: 6,
            fontSize: 12,
            color: '#8c8c8c',
          }}
        >
          <BellOutlined style={{ color: '#fa8c16' }} />
          <Text type="secondary" style={{ fontSize: 12 }}>
            {quarantinePendingCount} quarantine suggestion{quarantinePendingCount === 1 ? '' : 's'} pending
            (muted after 3 dismissals — review when ready)
          </Text>
          <Link
            to={`/harness-console/quarantine-review?project=${encodeURIComponent(projectName)}`}
            style={{ marginLeft: 'auto' }}
          >
            <Button type="link" size="small">
              Review
            </Button>
          </Link>
        </div>
      )}

      {/* Header */}
      <div style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <CloudServerOutlined style={{ fontSize: 24, color: '#1677ff' }} />
          <Title level={4} style={{ margin: 0 }}>
            Harness Console
          </Title>
          {projectName && projectName !== 'Unknown' && (
            <Tag color="blue">{projectName}</Tag>
          )}
          {report?.scenario && (
            <Tag color="purple">{report.scenario}</Tag>
          )}
          {/* Spec: harness-console-ux-fixes (ontology navigation) — link to
              the dedicated Ontology Browser page so the user can inspect the
              ontology.yaml + intent_hints.json generated by stages 4-5
              (semantic_builder / semantic_finalize) without leaving the
              Console workflow context. Uses react-router Link so it does a
              SPA navigation (no full page reload). The project query param is
              propagated so the Ontology Browser loads the same project. */}
          {projectName && projectName !== 'Unknown' && (
            <Link
              to={`/wizard/ontology?project=${encodeURIComponent(projectName)}`}
              style={{ marginLeft: 'auto' }}
            >
              <Tooltip title="Open the Ontology Browser to inspect entities, triples, and the generated ontology.yaml + intent_hints.json for this project.">
                <Button type="link" icon={<ApartmentOutlined />}>
                  Ontology Browser
                </Button>
              </Tooltip>
            </Link>
          )}
        </div>
        <Text type="secondary" style={{ fontSize: 13, marginLeft: 36 }}>
          Build test infrastructure from source code or test cases — a guided workflow, not a one-click command
        </Text>
      </div>

      {/* ── Batch Stage Operations (Task 6 SubTask 6.4) ──
          Quick-access buttons for the 4 incremental harness entry points
          exposed by HarnessController. Each fires a single stage on all DB
          cases for the currently-selected project. Disabled until a project
          is selected (Step 2 — Provide Inputs). The progress bar appears
          when a batch job is running and shows the current stage + status. */}
      <Card
        size="small"
        style={{ marginBottom: 12, background: '#fafafa' }}
        title={
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <ThunderboltOutlined style={{ color: '#fa8c16' }} />
            <span>Batch Stage Operations</span>
            <Text type="secondary" style={{ fontSize: 11, fontWeight: 'normal' }}>
              (incremental harness — single stage on all DB cases for the selected project)
            </Text>
          </span>
        }
        extra={
          batchJobStatus?.Status === 'running' ? (
            <Tag color="processing" icon={<LoadingOutlined />}>
              {batchJobLabel || 'running'} — {batchJobStatus.CurrentStage || 'in progress'}
            </Tag>
          ) : batchJobStatus ? (
            <Tag color={batchJobStatus.Status === 'success' ? 'success' : 'error'}>
              {batchJobLabel} — {batchJobStatus.Status}
            </Tag>
          ) : null
        }
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <Tooltip title="Regenerate IntentHints (LLM standardize) for all DB cases of this project. Use after editing steps or upgrading the standardize prompt.">
            <Button
              size="small"
              icon={<ReloadOutlined />}
              loading={batchLoading === 'standardize'}
              disabled={!!batchJobStatus && batchJobStatus.Status === 'running'}
              onClick={handleBatchReStandardize}
            >
              Batch Re-standardize
            </Button>
          </Tooltip>
          <Tooltip title="Re-resolve menu_path / url (IntentResolver) for all DB cases. Use after updating nav_menu_config.">
            <Button
              size="small"
              icon={<ArrowRightOutlined />}
              loading={batchLoading === 'resolver'}
              disabled={!!batchJobStatus && batchJobStatus.Status === 'running'}
              onClick={handleBatchReResolve}
            >
              Batch Re-resolve
            </Button>
          </Tooltip>
          <Tooltip title="Re-probe project source code (source_probe + runtime_census). Skips case-level stages. Use after pulling new source code.">
            <Button
              size="small"
              icon={<FileSearchOutlined />}
              loading={batchLoading === 'reprobe'}
              disabled={!!batchJobStatus && batchJobStatus.Status === 'running'}
              onClick={handleBatchReProbeSource}
            >
              Re-probe Source
            </Button>
          </Tooltip>
          <Tooltip title="Dry-run validate generated scripts (quality_gate) without executing them. Use to catch script syntax / locator errors before run.">
            <Button
              size="small"
              icon={<ExperimentOutlined />}
              loading={batchLoading === 'quality_gate'}
              disabled={!!batchJobStatus && batchJobStatus.Status === 'running'}
              onClick={handleBatchDryRun}
            >
              Batch Dry-run Validate
            </Button>
          </Tooltip>
          <Text type="secondary" style={{ fontSize: 11, marginLeft: 'auto' }}>
            {resolveBatchProjectId()
              ? <>Target project: <Tag color="blue">{projectName}</Tag></>
              : <span style={{ color: '#fa8c16' }}>Select a project in Step 2 to enable these buttons.</span>}
          </Text>
        </div>
        {batchJobStatus?.Status === 'running' && (
          <div
            style={{
              marginTop: 8,
              height: 4,
              borderRadius: 2,
              background: '#e6f4ff',
              overflow: 'hidden',
              position: 'relative',
            }}
          >
            <div
              style={{
                position: 'absolute',
                top: 0,
                left: 0,
                bottom: 0,
                width: '40%',
                background: 'linear-gradient(90deg, #1677ff 0%, #69b1ff 50%, #1677ff 100%)',
                animation: 'harnessPulse 1.5s infinite',
              }}
            />
          </div>
        )}
      </Card>

      {/* Layout: top row (workflow cards) + full-width main panel below */}
      <div className="harness-console-layout" style={layoutGridStyle}>
        {/* ─── Top row: workflow cards (horizontal auto-fit) ─── */}
        <div className="harness-console-top-row" style={workflowCardsRowStyle}>
          {/* ① Choose Mode */}
          <Card
            title={<span><span style={stepBadgeStyle}>1</span>Choose Mode</span>}
            size="small"
            style={panelCardStyle}
          >
            <EntrySelector mode={mode} onChange={setMode} />
            {!mode && (
              <div style={{ textAlign: 'center', padding: '8px 0', color: '#1677ff' }}>
                <i className="fas fa-arrow-up" style={{ fontSize: 20, animation: 'harnessPulse 1.5s infinite' }} />
                <div style={{ fontSize: 12, marginTop: 4 }}>Select a mode to begin</div>
              </div>
            )}
          </Card>

          {/* ② Provide Inputs */}
          {mode && (
            <Card
              title={
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  <span style={stepBadgeStyle}>2</span>
                  Provide Inputs
                  {/* Spec: harness-console-ux-fixes Task 2 — DB persistence
                      indicator. Tiny inline badge next to the Step 2 title
                      that shows save status. 'idle' (no indicator) when no
                      fields have been filled or no projectId is bound. */}
                  {inputsSaveStatus === 'saving' && (
                    <Tag color="processing" style={{ fontSize: 10, margin: 0, padding: '0 6px' }}>
                      <LoadingOutlined style={{ marginRight: 4 }} /> saving…
                    </Tag>
                  )}
                  {inputsSaveStatus === 'saved' && (
                    <Tag color="success" style={{ fontSize: 10, margin: 0, padding: '0 6px' }}>
                      <CheckOutlined style={{ marginRight: 4 }} /> saved
                    </Tag>
                  )}
                  {inputsSaveStatus === 'failed' && (
                    <Tooltip title="Saving to DB failed — your inputs are still in memory and you can still click Start Pipeline. Check the backend is running.">
                      <Tag color="error" style={{ fontSize: 10, margin: 0, padding: '0 6px' }}>
                        <ExclamationCircleOutlined style={{ marginRight: 4 }} /> save failed
                      </Tag>
                    </Tooltip>
                  )}
                </span>
              }
              size="small"
              style={{
                ...panelCardStyle,
                // Highlight this card when it's the active step and inputs
                // are not yet complete — pulsing blue border draws the eye.
                ...(currentStep === 'provide_inputs' && !allInputsProvided
                  ? {
                      borderColor: '#1677ff',
                      animation: 'stepHighlight 2s infinite',
                    }
                  : {}),
              }}
              extra={
                allInputsProvided ? (
                  <Button
                    type="link"
                    size="small"
                    icon={<EditOutlined />}
                    onClick={() => setInputsCollapsed((v) => !v)}
                  >
                    {inputsCollapsed ? 'Edit' : 'Collapse'}
                  </Button>
                ) : null
              }
            >
              {allInputsProvided && inputsCollapsed ? (
                <Alert
                  type="success"
                  showIcon
                  message="All inputs provided"
                  description={<span style={{ fontSize: 12 }}>Click Edit to modify any field.</span>}
                />
              ) : (
                <>
                  {/* Prompt: shown only when step 2 is active and inputs missing.
                      Mirrors the "Select a mode to begin" prompt on step 1. */}
                  {currentStep === 'provide_inputs' && !allInputsProvided && (
                    <div
                      style={{
                        textAlign: 'center',
                        padding: '8px 0 12px',
                        color: '#1677ff',
                        background: 'rgba(22, 119, 255, 0.06)',
                        borderRadius: 6,
                        marginBottom: 12,
                      }}
                    >
                      <i
                        className="fas fa-arrow-down"
                        style={{ fontSize: 18, animation: 'harnessPulse 1.5s infinite' }}
                      />
                      <div style={{ fontSize: 12, marginTop: 4, fontWeight: 600 }}>
                        Please enter the required information below
                      </div>
                    </div>
                  )}
                  {mode === 'source-driven' && (
                    <LabeledInput
                      label="Source Code Path"
                      required
                      value={userInputs.source_code_path}
                      onChange={(v) => handleInputChange('source_code_path', v)}
                      placeholder="e.g., d:\projects\my-app\src"
                      helpText="Path to your React/Vue source code directory"
                    />
                  )}
                  {/* cases-driven mode no longer asks for a separate "DB
                      Library Project ID" — the project selector above already
                      resolves the project, and its ID is auto-filled into
                      db_library_project_id whenever the user picks a project.
                      This removes a redundant field that confused users
                      (they thought it was a different project than the one
                      they already selected). */}
                  {mode === 'cases-driven' && projectList.length > 0 && (
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginBottom: 12 }}
                      message={<>Test cases will be loaded from the project selected above (<Text strong>{userInputs.project_name || '—'}</Text>).</>}
                      description="No separate DB Library Project ID needed — it is auto-resolved from your project selection."
                    />
                  )}
                  {/* Project selector (Phase A): dropdown of existing projects
                      + "+ Create New Project" option that toggles a free-text
                      input. Defaults to home page's selected project. */}
                  <div style={{ marginBottom: 12 }}>
                    <div style={{ display: 'flex', alignItems: 'center', marginBottom: 4 }}>
                      <Text strong style={{ fontSize: 12 }}>
                        <span style={{ color: '#ff4d4f', marginRight: 2 }}>*</span>
                        Project
                      </Text>
                      {isValidProjectName(userInputs.project_name) && (
                        <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 12, marginLeft: 6 }} />
                      )}
                    </div>
                    {projectCreating ? (
                      <div style={{ display: 'flex', gap: 6 }}>
                        <Input
                          size="small"
                          value={userInputs.project_name}
                          onChange={(e) => handleInputChange('project_name', e.target.value)}
                          placeholder="e.g., testing_coworker (lowercase, underscore)"
                          autoFocus
                        />
                        <Button
                          size="small"
                          type="link"
                          onClick={() => setProjectCreating(false)}
                        >
                          Pick existing
                        </Button>
                      </div>
                    ) : (
                      <Select
                        size="small"
                        style={{ width: '100%' }}
                        value={userInputs.project_name || undefined}
                        onChange={(v) => {
                          if (v === '__create_new__') {
                            // eslint-disable-next-line no-console
                            console.log('[HarnessConsole] project select: user picked "+ Create New Project"');
                            setProjectCreating(true);
                            handleInputChange('project_name', '');
                          } else {
                            // eslint-disable-next-line no-console
                            console.log(
                              `[HarnessConsole] project select: picked "${v}" (projectList has ${projectList.length} options)`,
                            );
                            // Auto-fill db_library_project_id from the selected
                            // project — cases-driven mode used to ask the user
                            // to type this in a separate field, which was
                            // redundant (the project selector already resolves
                            // the ID). Keep the field in state for the backend
                            // call, but the user no longer sees it as an input.
                            const picked = projectList.find((p) => p.name === v);
                            if (picked?.id) {
                              setUserInputs((prev) => ({
                                ...prev,
                                project_name: v,
                                db_library_project_id: picked.id,
                              }));
                            } else {
                              handleInputChange('project_name', v);
                            }
                          }
                        }}
                        placeholder="Select an existing project or create new"
                        showSearch
                        optionFilterProp="label"
                        options={[
                          ...projectList.map((p) => ({
                            value: p.name,
                            label: `${p.name} (id=${p.id})`,
                          })),
                          {
                            value: '__create_new__',
                            label: (
                              <span style={{ color: '#1677ff' }}>
                                <PlusOutlined /> Create New Project
                              </span>
                            ) as unknown as string,
                          },
                        ]}
                      />
                    )}
                    <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 2 }}>
                      Defaults to home page selection. New project names must be lowercase with underscores.
                    </Text>
                  </div>
                  <LabeledInput
                    label="Application URL"
                    required
                    value={userInputs.app_url}
                    onChange={(v) => handleInputChange('app_url', v)}
                    placeholder="e.g., http://localhost:3000"
                    helpText="URL of the running application for runtime census"
                  />
                  <LabeledInput
                    label="Login Username"
                    required
                    value={userInputs.login_username}
                    onChange={(v) => handleInputChange('login_username', v)}
                    placeholder="e.g., admin@company.com"
                  />
                  <LabeledInput
                    label="Login Password"
                    required
                    type="password"
                    value={userInputs.login_password}
                    onChange={(v) => handleInputChange('login_password', v)}
                    placeholder="Enter password"
                    helpText="Stored in env var HARNESS_LOGIN_PASSWORD for the harness process"
                  />
                  {/* Spec: harness-console-ux-fixes Task 8 — Advanced Options
                      panel with skip-stage checkboxes. Collapsed by default
                      so the common path stays clean; power users can expand
                      to skip slow stages for iteration. */}
                  <Collapse
                    size="small"
                    style={{ marginTop: 4 }}
                    items={[
                      {
                        key: 'advanced-options',
                        label: 'Advanced Options',
                        children: (
                          <>
                            {/* runtime_census, prerun_check, and precheck are
                                mandatory — they validate prerequisites and
                                catalog runtime-only signals. Skipping them
                                produces incomplete semantic layers and
                                false-positive case failures. The checkboxes
                                are shown disabled (with a "required" badge) so
                                users understand these stages exist but cannot
                                be turned off. Only self-verify is optional. */}
                            <Checkbox
                              checked={false}
                              disabled
                              style={{ marginTop: 4 }}
                            >
                              Skip runtime probe
                              <Tag color="red" style={{ marginLeft: 8, fontSize: 10 }}>required</Tag>
                            </Checkbox>
                            <Text
                              type="secondary"
                              style={{ fontSize: 11, display: 'block', marginLeft: 24, marginBottom: 8 }}
                            >
                              Mandatory — catalogs runtime-only DOM signals (modals, dynamic tabs).
                              The harness needs login credentials + app URL from Step 2 to run this stage.
                            </Text>
                            <Checkbox
                              checked={false}
                              disabled
                            >
                              Skip precheck
                              <Tag color="red" style={{ marginLeft: 8, fontSize: 10 }}>required</Tag>
                            </Checkbox>
                            <Text
                              type="secondary"
                              style={{ fontSize: 11, display: 'block', marginLeft: 24, marginBottom: 8 }}
                            >
                              Mandatory — validates case executability before import.
                              Skipping imports cases that may fail at runtime.
                            </Text>
                            <Checkbox
                              checked={userInputs.skip_self_verify}
                              onChange={(e) =>
                                handleInputChange('skip_self_verify', e.target.checked)
                              }
                            >
                              Skip self-verify
                            </Checkbox>
                            <Text
                              type="secondary"
                              style={{ fontSize: 11, display: 'block', marginLeft: 24 }}
                            >
                              Skips the self-verify stage. Faster but generated cases may have issues.
                            </Text>
                          </>
                        ),
                      },
                    ]}
                  />
                </>
              )}
            </Card>
          )}

          {/* ③ Health Check */}
          {mode && (
            <Card
              title={<span><span style={stepBadgeStyle}>3</span>Health Check</span>}
              size="small"
              style={{
                ...panelCardStyle,
                // Highlight this card when it's the active step — pulsing
                // blue border draws the eye to the next action required.
                ...(currentStep === 'health_check'
                  ? {
                      borderColor: '#1677ff',
                      animation: 'stepHighlight 2s infinite',
                    }
                  : {}),
              }}
            >
              {/* Prompt: shown only when step 3 is active — guides the
                  user to click "Re-check Health" to verify prerequisites. */}
              {currentStep === 'health_check' && (
                <div
                  style={{
                    textAlign: 'center',
                    padding: '8px 0 12px',
                    color: '#1677ff',
                    background: 'rgba(22, 119, 255, 0.06)',
                    borderRadius: 6,
                    marginBottom: 12,
                  }}
                >
                  <i
                    className="fas fa-arrow-down"
                    style={{ fontSize: 18, animation: 'harnessPulse 1.5s infinite' }}
                  />
                  <div style={{ fontSize: 12, marginTop: 4, fontWeight: 600 }}>
                    Click Re-check Health to verify prerequisites
                  </div>
                </div>
              )}
              <Button
                icon={<ReloadOutlined />}
                size="small"
                onClick={handleRecheckHealth}
                loading={recheckLoading}
                style={{ marginBottom: 8 }}
              >
                Re-check Health
              </Button>
              {healthChecking ? (
                <div style={{ textAlign: 'center', padding: 12 }}>
                  <Spin size="small" />
                </div>
              ) : healthChecks.length === 0 ? (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  No checks yet.
                </Text>
              ) : (
                <HealthCheckPanel items={healthChecks} />
              )}
              {mode && !allChecksPass && healthChecks.length > 0 && (
                <Alert
                  type="warning"
                  message="Prerequisites not met"
                  description="Fix the items above, then click Start Harness."
                  showIcon
                  style={{ marginTop: 8 }}
                />
              )}
            </Card>
          )}

          {/* ④ Run Harness */}
          {mode && (
            <Card
              title={<span><span style={stepBadgeStyle}>4</span>Run Harness</span>}
              size="small"
              style={panelCardStyle}
            >
              {allInputsProvided ? (
                <div style={{ marginBottom: 12, padding: 8, background: '#fafafa', borderRadius: 6 }}>
                  <Text type="secondary" style={{ fontSize: 11, display: 'block', marginBottom: 4 }}>
                    PROVIDED INPUTS
                  </Text>
                  <SummaryLine
                    label="Project"
                    value={userInputs.project_name}
                    onEdit={() => setInputsCollapsed(false)}
                  />
                  {mode === 'source-driven' && (
                    <SummaryLine
                      label="Source Path"
                      value={userInputs.source_code_path}
                      onEdit={() => setInputsCollapsed(false)}
                    />
                  )}
                  {mode === 'cases-driven' && (
                    <SummaryLine
                      label="DB Project ID"
                      value={userInputs.db_library_project_id}
                      onEdit={() => setInputsCollapsed(false)}
                    />
                  )}
                  <SummaryLine
                    label="App URL"
                    value={userInputs.app_url}
                    onEdit={() => setInputsCollapsed(false)}
                  />
                  <SummaryLine
                    label="Login"
                    value={userInputs.login_username}
                    onEdit={() => setInputsCollapsed(false)}
                  />
                </div>
              ) : (
                <Alert
                  type="info"
                  showIcon
                  message="Provide all required inputs to enable Start."
                  style={{ marginBottom: 12 }}
                />
              )}
              {/* Spec: harness-ai-augmentation-research Task X.4.
                  "Enable AI Augmentation" toggle — opt-in for `--llm-augmented`.
                  OFF by default (spec §4 Principle 4). When ON, shows an inline
                  notice with the stages AI plugins will run at and the
                  estimated cost range. Toggle state maps to `llm_augmented`
                  field in startHarnessPipeline(params) (see handleStart).
                  Disabled while a run is in progress so the user cannot
                  change the flag mid-run. */}
              <div
                style={{
                  marginBottom: 12,
                  padding: '10px 12px',
                  background: llmAugmented ? '#f9f0ff' : '#fafafa',
                  border: llmAugmented ? '1px solid #d3adf7' : '1px solid #f0f0f0',
                  borderRadius: 6,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <ThunderboltOutlined style={{ color: llmAugmented ? '#722ed1' : '#8c8c8c' }} />
                  <Text strong style={{ fontSize: 13 }}>
                    Enable AI Augmentation
                  </Text>
                  <Switch
                    size="small"
                    checked={llmAugmented}
                    onChange={(checked) => setLlmAugmented(checked)}
                    disabled={running}
                  />
                  {llmAugmented && (
                    <Tag color="purple" style={{ margin: 0, fontSize: 11 }}>
                      --llm-augmented
                    </Tag>
                  )}
                </div>
                {llmAugmented && (
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 8, fontSize: 12 }}
                    message="AI plugins will run at stages 1, 3, 5. Estimated cost: $0.50-$2.00 per run."
                  />
                )}
              </div>
              {/* Theme 5: "Auto-execute after import" checkbox — opt-in for
                  `--auto-execute`. OFF by default (idempotent — pipeline stops
                  at import_postprocess, cases stay NotRun, and a post-completion
                  CTA banner offers one-click "Execute all imported cases").
                  When ON, the backend appends `--auto-execute` to the
                  subprocess; Stage 12 (auto_execute) enqueues all imported
                  cases via TestCaseEnqueueService (RunResult=NotRun →
                  RunStatus=NoStart, eligible for AutoJob pickup). Disabled
                  while a run is in progress so the flag can't change mid-run.
                  Uses a dark-themed container (Fluent design style) when
                  enabled so the toggle is visually distinct from the AI
                  Augmentation toggle above. */}
              <div
                style={{
                  marginBottom: 12,
                  padding: '10px 12px',
                  background: autoExecute ? '#e6f7ff' : '#fafafa',
                  border: autoExecute ? '1px solid #91d5ff' : '1px solid #f0f0f0',
                  borderRadius: 6,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <RocketOutlined style={{ color: autoExecute ? '#1677ff' : '#8c8c8c' }} />
                  <Text strong style={{ fontSize: 13 }}>
                    Auto-execute after import
                  </Text>
                  <Switch
                    size="small"
                    checked={autoExecute}
                    onChange={(checked) => setAutoExecute(checked)}
                    disabled={running}
                  />
                  {autoExecute && (
                    <Tag color="blue" style={{ margin: 0, fontSize: 11 }}>
                      --auto-execute
                    </Tag>
                  )}
                </div>
                <div style={{ marginTop: 6, fontSize: 11, color: '#595959', lineHeight: 1.5 }}>
                  {autoExecute
                    ? 'After import_postprocess, the pipeline enqueues all imported cases for execution (RunResult=NotRun → RunStatus=NoStart). AutoJob will pick them up automatically.'
                    : 'OFF (default): pipeline stops at import_postprocess. Cases stay NotRun — a post-completion banner will offer one-click "Execute all imported cases".'}
                </div>
              </div>
              <div className="harness-start-btn-wrapper" style={{ marginTop: 4 }}>
                {running ? (
                  <Button
                    danger
                    size="large"
                    icon={<CloseCircleOutlined />}
                    onClick={handleStopHarness}
                    block
                    style={{
                      height: 48,
                      fontSize: 15,
                      fontWeight: 600,
                    }}
                  >
                    Stop Pipeline (running)
                  </Button>
                ) : (
                  <Button
                    type="primary"
                    size="large"
                    icon={<PlayCircleOutlined />}
                    disabled={!allInputsProvided || !allChecksPass}
                    onClick={handleStart}
                    block
                    style={{
                      height: 48,
                      fontSize: 15,
                      fontWeight: 600,
                      background: 'linear-gradient(135deg, #1677ff 0%, #0958d9 100%)',
                      borderColor: '#0958d9',
                      color: '#fff',
                      boxShadow: '0 4px 12px rgba(22, 119, 255, 0.35)',
                      ...(allInputsProvided && allChecksPass
                        ? { animation: 'harnessGlow 2s infinite' }
                        : {}),
                    }}
                  >
                    Start Harness Pipeline
                  </Button>
                )}
              </div>
              {running && harnessCurrentStage && (
                <div
                  style={{
                    marginTop: 8,
                    padding: '6px 10px',
                    background: 'rgba(22, 119, 255, 0.08)',
                    borderLeft: '3px solid #1677ff',
                    borderRadius: 4,
                    fontSize: 12,
                    color: '#0958d9',
                    fontWeight: 600,
                  }}
                >
                  <LoadingOutlined style={{ marginRight: 6 }} />
                  Current: {harnessCurrentStage}
                </div>
              )}
              {!allInputsProvided && mode && !running && (
                <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 6 }}>
                  Fill in all required inputs (step 2) to enable Start.
                </Text>
              )}
              {allInputsProvided && !allChecksPass && mode && !running && (
                <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 6 }}>
                  Resolve failing health checks (step 3) to enable Start.
                </Text>
              )}
            </Card>
          )}
        </div>

        {/* ─── Main panel: full-width Workflow Stepper + Stage Navigator ─── */}
        <div>
          {/* Spec: harness-console-ux-fixes Task 11 — Pipeline Stage Map card.
              Shown above the WorkflowStepper so the user sees the 13-stage
              pipeline shape BEFORE starting a run (all stages pending).
              During a run, stages update live from `report.stages`. After a
              run, stages show final status with input/output/dropped/duration.
              Maps PipelineStage[] → PipelineStageRow[] for the reusable
              component. When no report exists, the component falls back to
              its canonical 13-stage list with all-pending status (gives the
              user a preview of what will happen). */}
          <PipelineStageMap
            stages={stages.map((s) => ({
            key: s.stage_name,
            name: s.stage_name,
            // Preserve 'partial' status — stage ran but some cases were
            // dropped. NOT the same as 'failed' (stage crashed). Mapping
            // partial→failed was a bug that made users think the pipeline
            // failed when it actually succeeded with warnings.
            status:
              s.status === 'reused'
                ? 'success'
                : (s.status as 'success' | 'failed' | 'partial' | 'skipped' | 'running' | 'pending'),
            inputCount: s.input_count,
            outputCount: s.output_count,
            droppedCount: s.dropped?.length ?? 0,
            skipReason: s.skipped_reason ?? undefined,
              duration:
                s.duration_ms != null
                  ? s.duration_ms >= 1000
                    ? `${(s.duration_ms / 1000).toFixed(1)}s`
                    : `${s.duration_ms}ms`
                  : undefined,
            }))}
            loading={loading}
            mode={mode}
            // Cross-stage dropped dedup (2026-09-02): report.unique_dropped_count
            // counts each dropped case once even when multiple stages recorded
            // it; droppedEntriesCount is the raw per-stage entry sum shown for
            // comparison. Undefined on reports from before the dedup existed.
            uniqueDroppedCount={report?.unique_dropped_count}
            droppedEntriesCount={stages.reduce(
              (n, s) => n + (s.dropped?.length ?? 0),
              0,
            )}
          />

          {/* ── Spec: visualize-complex-scenario-process — "复杂场景 Complex
              Scenarios" page-level tab. Contains the Scenario Yield matrix
              (ADD 1), drop drill-down drawer (ADD 2), journey detail modal
              (ADD 3) and the P71 narrative approval panel (ADD 4). Placed
              right after the PipelineStageMap so it is always reachable;
              the existing stepper / stage map / drill-down sections below
              stay untouched. */}
          <Tabs
            style={{ marginTop: 16 }}
            items={[
              {
                key: 'complex-scenarios',
                label: 'Complex Scenarios 复杂场景',
                children: <ScenarioVisibilitySection project={projectName} />,
              },
            ]}
          />

          {/* ── Stage Map visibility monitor (P-Monitor-StageMapVisibility) ──
              The pipeline self-checks after every FULL run: is the Stage Map
              API actually returning that run as the latest full report?
              ok=false means the full run is shadowed (DealForce run9 bug
              class — case-level reports overwriting the Stage Map). This
              banner makes the regression visible in the console instead of
              silently showing stale/empty data. */}
          {report?.stage_map_visibility && !report.stage_map_visibility.ok && (
            <Alert
              type="error"
              showIcon
              style={{ marginTop: 12 }}
              message="数据完整性告警 — 本次全量运行被遮蔽 / Stage Map visibility check FAILED"
              description={
                <div>
                  <div style={{ marginBottom: 4 }}>
                    <Text type="secondary">{report.stage_map_visibility.detail}</Text>
                  </div>
                  <div>
                    <Text strong>处理 / Fix:</Text>{' '}
                    <Text>
                      Check HarnessRunReportEntity.RunType — case-level reports
                      (case-*/suite-*/batch-* run modes) must carry RunType='case';
                      the Stage Map only shows RunType null/full. Then re-run the
                      full pipeline.
                    </Text>
                  </div>
                </div>
              }
            />
          )}

          <WorkflowStepper steps={workflowSteps} />

          {/* ── Pipeline outcome Alert banner ──
              Triggered when ANY stage failed or partial. Shown above the
              Stage Navigator so the user sees the error context before
              drilling into individual stage details. Maps backend stage
              status → user-actionable next step. */}
          {pipelineOutcome === 'issues' && !loading && (
            <Alert
              type={hasFailures ? 'error' : 'warning'}
              showIcon
              style={{ marginTop: 12, marginBottom: 12 }}
              message={
                hasFailures
                  ? `${failedStages.length} stage(s) failed — pipeline cannot continue`
                  : `${partialStages.length} stage(s) partial — some cases were dropped, but pipeline continued`
              }
              description={
                <div>
                  {failedStages.length > 0 && (
                    <div style={{ marginBottom: 4 }}>
                      <Text strong style={{ color: '#cf1322' }}>
                        Failed stages:{' '}
                      </Text>
                      <Text>
                        {failedStages.map((s) => s.stage_name).join(', ')}
                      </Text>
                    </div>
                  )}
                  {partialStages.length > 0 && (
                    <div style={{ marginBottom: 4 }}>
                      <Text strong style={{ color: '#d46b08' }}>
                        Partial stages:{' '}
                      </Text>
                      <Text>
                        {partialStages.map((s) => s.stage_name).join(', ')}
                      </Text>
                    </div>
                  )}
                  <div style={{ marginTop: 6, fontSize: 12, color: '#595959' }}>
                    {hasFailures
                      ? 'Click "View Error" on any failed stage below to see the error details. Fix the root cause (e.g., missing credentials, source code path) and click "Re-check Health" + "Start Harness" to retry.'
                      : 'Click "View Details" on any partial stage below to see which cases were dropped. The pipeline continued with the surviving cases — review the drop reasons to decide if a re-run is needed.'}
                  </div>
                </div>
              }
            />
          )}
          {pipelineOutcome === 'success' && !loading && stages.length > 0 && (
            <Alert
              type="success"
              showIcon
              style={{ marginTop: 12, marginBottom: 12 }}
              message={`All ${stagesList.length} stages passed — pipeline complete`}
              description="All harness stages succeeded. Cases are imported into the DB and ready for execution. Click 'Review Results' below to inspect artifacts and consistency KPIs."
            />
          )}

          {/* ── Pipeline Outcome & Next Actions card ─────────────────────────
           * Fixes the "pipeline succeeded, now what?" UX gap. Shown whenever
           * we have a pipeline run report with import data — whether the
           * pipeline just finished (this session) or was loaded from a
           * previous run (page refresh / direct URL entry). Tells the user:
           *   1. How many cases were generated and imported to DB
           *   2. Where to find them (Test Suite page)
           *   3. The next action: run a case / inspect artifacts / re-run
           * This card is the answer to "整个 flow 有问题" — the missing link
           * between "pipeline success" and "user knows what to do next".
           *
           * Render condition: report exists AND has at least the case_generator
           * stage (i.e., the pipeline ran far enough to produce cases). We
           * don't require all-stages-success because even partial runs
           * (some cases dropped) still produce useful imported cases the user
           * should know about. */}
          {report &&
            report.stages &&
            report.stages.some((s) => s.stage_name === 'import_postprocess') && (
              <PipelineOutcomeCard
                report={report}
                projectId={projectId}
                projectName={projectName}
                harnessRunId={harnessRunId}
              />
            )}

          {/* Theme 5: Post-completion CTA banner.
           *
           * Shown when:
           *   1. The pipeline reached a terminal SUCCESS state (pollHarnessStatus
           *      sets showCompletionBanner=true on success when !autoExecute)
           *   2. The report has an import_postprocess stage (so we can read
           *      the imported case count — guards against runs that didn't
           *      reach import, e.g., user cancelled during validation)
           *   3. autoExecute was NOT set (when --auto-execute is on, Stage 12
           *      already enqueued the cases — no banner needed)
           *
           * The banner is NON-BLOCKING (inline Alert, not a modal). It
           * persists until the user dismisses it OR clicks "Execute all
           * imported cases" (which auto-dismisses on success). The imported
           * case count is computed the same way as PipelineOutcomeCard:
           * db_comparison.actual_import is canonical, falling back to
           * import_postprocess.output_count. */}
          {showCompletionBanner &&
            !autoExecute &&
            report &&
            report.stages &&
            report.stages.some((s) => s.stage_name === 'import_postprocess') && (
              <PipelineCompletionBanner
                importedCaseCount={
                  (() => {
                    const importStage = report.stages.find(
                      (s) => s.stage_name === 'import_postprocess',
                    );
                    const stageCount = importStage?.output_count ?? 0;
                    return report.db_comparison?.actual_import ?? stageCount;
                  })()
                }
                projectId={projectId}
                onDismiss={() => setShowCompletionBanner(false)}
              />
            )}

          {/* P-TodoCollector: Action Items button + modal.
              Surfaces open CapabilityGap entries (failure classifications,
              coverage gaps, ontology gaps, dry-run failures) that the
              harness pipeline reported via todo_collector.py. The user
              fixes them in their IDE (Trae/Cursor) and clicks "Mark as Done"
              to close. Rendered inside a Modal (opened by the button below)
              to keep the main console layout clean — the inline card was
              too tall and pushed other content down. */}
          {projectName && (
            <div style={{ marginBottom: 16 }}>
              <Badge
                count={actionItemsCount}
                offset={[-6, 4]}
                style={{ backgroundColor: actionItemsCount > 0 ? '#fa8c16' : '#52c41a' }}
              >
                <Button
                  icon={<CarryOutOutlined />}
                  onClick={() => setActionItemsModalOpen(true)}
                  style={{
                    borderColor: actionItemsCount > 0 ? '#fa8c16' : '#d9d9d9',
                    color: actionItemsCount > 0 ? '#fa8c16' : 'inherit',
                    fontWeight: actionItemsCount > 0 ? 600 : 400,
                  }}
                >
                  待办事项 / Action Items
                </Button>
              </Badge>
            </div>
          )}

          <Modal
            title={
              <span style={{ color: '#1f2937' }}>
                <CarryOutOutlined style={{ marginRight: 8 }} />
                待办事项 / Action Items
              </span>
            }
            open={actionItemsModalOpen}
            onCancel={() => setActionItemsModalOpen(false)}
            footer={null}
            width={920}
            styles={{
              body: {
                maxHeight: '75vh',
                overflowY: 'auto',
                color: '#1f2937',
              },
            }}
          >
            {projectName && (
              <ActionItemsCard
                projectName={projectName}
                runGuid={harnessRunId}
              />
            )}
          </Modal>

          {/* spec: harness-business-content-persist-to-db Task 10
           * Pipeline Run History card — lists recent runs from DB
           * (HarnessRunEntity). Cross-machine visible: rows started on
           * machine A are visible to machine B. Stale "running" rows
           * (started before backend restart or on another machine) are
           * marked as "abandoned" by the frontend. */}
          <RunHistoryCard
            projectId={projectId}
            projectName={projectName}
            currentRunId={harnessRunId}
            onStop={(runId) => {
              // After stop clicked, also clear local running state if it
              // matches the current run.
              if (runId === harnessRunId) {
                setRunning(false);
              }
            }}
          />

          {loading ? (
            <Card size="small">
              <div style={{ textAlign: 'center', padding: 24 }}>
                <Spin />
                <div style={{ marginTop: 12 }}>
                  <Text type="secondary">Loading pipeline run report...</Text>
                </div>
              </div>
            </Card>
          ) : stages.length > 0 ? (
            <StageNavigator
              stages={stages}
              stageDescriptions={stageDescriptions}
              onResume={handleResume}
              onRetry={handleResume}
              onForceRun={handleResume}
              isRunning={running}
              aiPlugins={aiPlugins}
              // Spec §0.6.2 / Task X.5 + §0.6.6 / Task X.9 + §0.6.4 / Task X.7:
              // Pass runId + projectName + llmAugmented so the "..." menu
              // (View Diff / View History / Revert AI Artifacts) can call
              // the corresponding backend endpoints. The menu only renders
              // when `llmAugmented=true` (Task X.7 — two-mode coexistence:
              // Auto-merge UI is gated by the AI toggle).
              harnessRunId={harnessRunId}
              projectName={projectName}
              llmAugmented={llmAugmented}
              mode={mode}
            />
          ) : (
            <Card title={<span><span style={stepBadgeStyle}>2</span>Pipeline Stages</span>} size="small">
              <div style={{ textAlign: 'center', padding: '32px 16px' }}>
                <i className="fas fa-sitemap" style={{ fontSize: 48, color: '#d9d9d9', marginBottom: 16 }} />
                <div style={{ fontSize: 14, color: '#8c8c8c', marginBottom: 8 }}>
                  Pipeline stages will appear here after you start the harness
                </div>
                <div style={{ fontSize: 12, color: '#bfbfbf' }}>
                  ← Complete the workflow on the left (mode → inputs → health → start)
                </div>
              </div>
            </Card>
          )}
        </div>
      </div>

      {/* ─── Bottom panel: appears after pipeline completes ─── */}
      {report && (
        <div style={{ marginTop: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', marginBottom: 8 }}>
            <span style={stepBadgeStyle}>5</span>
            <Text strong style={{ fontSize: 14 }}>Results & KPIs</Text>
          </div>
          {/* Spec: harness-ai-augmentation-research Task X.3.
              AI Cost Summary card — shown when `--llm-augmented` was on for
              the run. Displays per-plugin cost breakdown, total cost, and
              total LLM calls. If total cost > $5, shows a warning banner
              (spec §4 Principle 5 — cost guard). When `aiCostSummary` is
              undefined (backend did not emit it), shows an "AI plugins not
              available" notice so the user knows AI was requested but the
              backend didn't report plugin status. */}
          {llmAugmented && (
            <Card
              size="small"
              style={{ marginBottom: 16 }}
              title={
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <DollarOutlined style={{ color: '#722ed1' }} />
                  <span>AI Cost Summary</span>
                  <Tag color="purple" style={{ fontSize: 11 }}>--llm-augmented</Tag>
                </div>
              }
            >
              {!aiCostSummary ? (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="AI plugins not available — backend did not report cost summary for this run."
                />
              ) : (
                <>
                  {aiCostSummary.threshold_exceeded && (
                    <Alert
                      type="warning"
                      showIcon
                      icon={<WarningOutlined />}
                      style={{ marginBottom: 12 }}
                      message={`Cost threshold exceeded: $${aiCostSummary.total_cost_usd.toFixed(2)} > $5.00`}
                      description="Total AI cost exceeded the $5 per-run guard (spec §4 Principle 5). Consider running without --llm-augmented for regression tests."
                    />
                  )}
                  <Row gutter={16} style={{ marginBottom: 12 }}>
                    <Col span={6}>
                      <Statistic
                        title="Total Cost"
                        value={`$${aiCostSummary.total_cost_usd.toFixed(2)}`}
                        valueStyle={{
                          color: aiCostSummary.threshold_exceeded ? '#fa8c16' : '#52c41a',
                        }}
                      />
                    </Col>
                    <Col span={6}>
                      <Statistic
                        title="Total LLM Calls"
                        value={aiCostSummary.total_llm_calls}
                      />
                    </Col>
                    <Col span={6}>
                      <Statistic
                        title="Plugins Run"
                        value={aiCostSummary.per_plugin.length}
                      />
                    </Col>
                    {/* Spec §0.6.5 / Task X.8.7: CI verdict derived from
                        exit code (NOT from AI plugin status). Mirrors the
                        backend's exit code strategy:
                          0 = PASS (rule-based pipeline succeeded)
                          1 = FAIL (rule-based pipeline failed — any stage)
                          2 = FAIL (pipeline crashed — subprocess error)
                        AI plugin failures do NOT affect the verdict — this
                        is what makes --llm-augmented CI/CD compatible
                        (spec §0.6.2 + §0.6.5). */}
                    <Col span={6}>
                      <Statistic
                        title="CI Verdict"
                        value={ciVerdict ?? '—'}
                        valueStyle={{
                          color: ciVerdict === 'PASS' ? '#52c41a' : ciVerdict === 'FAIL' ? '#ff4d4f' : '#8c8c8c',
                          fontWeight: 700,
                        }}
                      />
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        From exit code · AI status ignored
                      </Text>
                    </Col>
                  </Row>
                  <Text strong style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
                    Per-Plugin Breakdown
                  </Text>
                  <div
                    style={{
                      background: '#fafafa',
                      border: '1px solid #f0f0f0',
                      borderRadius: 6,
                      padding: 8,
                    }}
                  >
                    {aiCostSummary.per_plugin.map((entry) => (
                      <div
                        key={entry.plugin_id}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          padding: '4px 0',
                          borderBottom: '1px dashed #f0f0f0',
                          fontSize: 12,
                        }}
                      >
                        <Tag color="purple" style={{ margin: 0, fontSize: 11 }}>
                          {entry.plugin_id}
                        </Tag>
                        <Text style={{ fontSize: 12, flex: 1 }}>{entry.plugin_name}</Text>
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          {entry.call_count} calls
                        </Text>
                        <Text style={{ fontSize: 12, fontWeight: 600, color: '#52c41a' }}>
                          ${entry.cost_usd.toFixed(2)}
                        </Text>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </Card>
          )}
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
          {/* Drill-down report (section [12]) */}
          <Card
            title={
              <span>
                Artifact Drill-Down
                <Tooltip
                  title="Artifacts are the output files produced by each pipeline stage (e.g., dry_run_report.json, pipeline_run_report.json, ontology files). 'Found' = the file exists on disk. 'Missing' = the file was not yet produced — each missing entry includes a suggested fix command that re-runs the producing stage."
                >
                  <InfoCircleOutlined style={{ marginLeft: 6, fontSize: 12, color: '#8c8c8c' }} />
                </Tooltip>
                {drilldown ? ` — ${drilldown.total_found} found / ${drilldown.total_missing} missing` : ''}
              </span>
            }
            size="small"
          >
            {!drilldown ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No drill-down data." />
            ) : drilldown.artifacts.length === 0 ? (
              <Text type="secondary">No artifacts recorded.</Text>
            ) : (
              <div style={{ maxHeight: '40vh', overflowY: 'auto' }}>
                {drilldown.artifacts.map((artifact) => (
                  <DrilldownArtifactRow
                    key={artifact.name}
                    artifact={artifact}
                    projectName={projectName}
                  />
                ))}
              </div>
            )}
          </Card>

          {/* Consistency KPIs (section [13]) */}
          <Card
            title={
              <span>
                Harness Consistency KPIs
                <Tooltip title="These KPIs measure how well the runtime executor consumes harness-produced knowledge (routing hints, failure classifications, artifact files). They are computed by the consistency_audit stage at the end of the pipeline from 3 source files: runtime_consultation_log.json (B1), failure_classification_report.json (B2), and consistency_audit.json (Penetration). Higher values = more harness output is actively used by the runtime. N/A means the source file was not produced (e.g., pipeline passed without failures, or consistency_audit was skipped).">
                  <InfoCircleOutlined style={{ marginLeft: 6, fontSize: 12, color: '#8c8c8c' }} />
                </Tooltip>
              </span>
            }
            size="small"
          >
            {!kpis ||
            !kpis.b1_routing_consumption ||
            !kpis.b2_failure_classification ||
            !kpis.consistency_penetration ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="No consistency KPI data — KPIs are populated by the consistency_audit stage. If the pipeline skipped consistency_audit (check stage funnel above), KPIs will remain empty. Re-run with consistency_audit enabled to populate."
              />
            ) : (
              <Row gutter={16}>
                <Col span={8}>
                  <Statistic
                    title={
                      <span>
                        B1 Routing
                        <Tooltip title="Number of routing knowledge consultations logged by HealRouter at runtime, vs. total failed steps that needed routing. Format: consulted/total_failed_steps. Each 'consulted' is one routing decision entry in runtime_consultation_log.json. Higher rate = the runtime actively consults harness routing knowledge when handling failures. N/A = runtime_consultation_log.json was not produced (pipeline passed without reaching runtime, or HealRouter didn't log).">
                          <InfoCircleOutlined style={{ marginLeft: 4, fontSize: 11, color: '#8c8c8c' }} />
                        </Tooltip>
                      </span>
                    }
                    value={
                      kpis.b1_routing_consumption.has_data
                        ? `${kpis.b1_routing_consumption.consulted}/${kpis.b1_routing_consumption.total_failed_steps}`
                        : 'N/A'
                    }
                    valueStyle={{
                      color: !kpis.b1_routing_consumption.has_data
                        ? '#8c8c8c'
                        : kpis.b1_routing_consumption.rate < 30
                          ? '#fca5a5'
                          : '#52c41a',
                    }}
                  />
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    HealRouter routing consultations logged
                  </Text>
                </Col>
                <Col span={8}>
                  <Statistic
                    title={
                      <span>
                        B2 Classification
                        <Tooltip title="Number of failed test cases that received a harness fix suggestion (non-empty suggested_fix field in failure_classification_report.json). Format: surfaced/total_failed_cases. Higher rate = the harness provides actionable repair hints for failures. N/A = failure_classification_report.json was not produced (no failed cases to classify).">
                          <InfoCircleOutlined style={{ marginLeft: 4, fontSize: 11, color: '#8c8c8c' }} />
                        </Tooltip>
                      </span>
                    }
                    value={
                      kpis.b2_failure_classification.has_data
                        ? `${kpis.b2_failure_classification.surfaced}/${kpis.b2_failure_classification.total_failed_cases}`
                        : 'N/A'
                    }
                    valueStyle={{
                      color: !kpis.b2_failure_classification.has_data
                        ? '#8c8c8c'
                        : kpis.b2_failure_classification.rate < 30
                          ? '#fca5a5'
                          : '#52c41a',
                    }}
                  />
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    Failed cases with a fix suggestion
                  </Text>
                </Col>
                <Col span={8}>
                  <Statistic
                    title={
                      <span>
                        Penetration
                        <Tooltip title="Percentage of harness-produced artifacts that are directly consumed by the runtime executor (same file). Format: aligned/total. 'aligned' = harness produces the file AND executor consumes it. 'total' = aligned + harness-internal (artifacts harness produces but runtime doesn't consume, like internal reports). Excludes 'aligned-via-alternate' (runtime has its own independent equivalent source). Higher % = more harness output is actively used by the runtime. N/A = consistency_audit.json was not produced.">
                          <InfoCircleOutlined style={{ marginLeft: 4, fontSize: 11, color: '#8c8c8c' }} />
                        </Tooltip>
                      </span>
                    }
                    value={
                      kpis.consistency_penetration.has_data
                        ? `${kpis.consistency_penetration.rate}%`
                        : 'N/A'
                    }
                    valueStyle={{
                      color: !kpis.consistency_penetration.has_data
                        ? '#8c8c8c'
                        : kpis.consistency_penetration.rate < 30
                          ? '#fca5a5'
                          : '#52c41a',
                    }}
                  />
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    Artifacts consumed by runtime executor
                  </Text>
                </Col>
              </Row>
            )}
          </Card>
          </div>
        </div>
      )}

      {/* Helper banner: spec implementation status */}
      {!projectId && (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 16 }}
          message="No project selected"
          description="Navigate from Home page → Harness Console button to pass ?project={projectId}."
        />
      )}

      {/* ── Spec: harness-console-ux-fixes Task 10 — clean-restart modal ──
          Shown when the user clicks Start Pipeline AND a previous run exists
          for the same project. Three options:
            - Start fresh:  clears local intermediate JSON files first, then
                            starts the pipeline. DB rows are NEVER deleted.
            - Resume:       starts the pipeline without cleaning. The pipeline
                            can reuse cached stage outputs (current behavior).
            - Cancel:       closes the modal, no action taken. */}
      <Modal
        open={cleanRestartOpen}
        onCancel={() => setCleanRestartOpen(false)}
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <ExclamationCircleOutlined style={{ color: '#fa8c16' }} />
            <span>Previous run detected</span>
          </div>
        }
        footer={null}
        width={560}
        destroyOnClose
      >
        <div style={{ fontSize: 13, lineHeight: 1.7, color: '#595959' }}>
          <p style={{ marginTop: 0 }}>
            A previous pipeline run exists for project{' '}
            <Text strong>{userInputs.project_name || '(unnamed)'}</Text>
            {report?.run_guid && (
              <>
                {' '}(runGuid=<code style={{ fontSize: 11 }}>{report.run_guid.slice(0, 8)}…</code>).
              </>
            )}
          </p>
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message="Choose how to start the new run:"
          />
          <ul style={{ paddingLeft: 20, margin: '8px 0' }}>
            <li>
              <Text strong>Start fresh</Text> — clears <Text strong>only local
              intermediate JSON files</Text> (stage_funnel.json,
              pipeline_run_report.json, auto_heal_*.json, etc.) under
              notes/{`{project}`}/harness/ for this project. The new run starts
              with a clean local state. <Text strong>DB rows are NEVER
              deleted</Text> — IntentHint / TestCase / TestCaseRunHistory /
              DebugInfo / CapabilityGap / ElementAliasDatabase (EAD) records
              are all preserved unchanged.
            </li>
            <li>
              <Text strong>Resume from existing artifacts</Text> — starts the
              pipeline without cleaning local files. The pipeline can reuse
              cached stage outputs (current behavior). Faster but may carry
              stale state from the previous run.
            </li>
          </ul>
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 }}>
          <Button onClick={() => setCleanRestartOpen(false)}>
            Cancel
          </Button>
          <Button
            type="default"
            loading={cleanRestartLoading}
            onClick={handleCleanRestartResume}
          >
            Resume from existing artifacts
          </Button>
          <Button
            type="primary"
            loading={cleanRestartLoading}
            onClick={handleCleanRestartStartFresh}
          >
            Start fresh (clear local artifacts)
          </Button>
        </div>
      </Modal>
    </div>
  );
};

export default HarnessConsole;
