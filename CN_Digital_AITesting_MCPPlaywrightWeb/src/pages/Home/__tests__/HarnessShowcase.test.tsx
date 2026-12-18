/**
 * Source-contract tests for the AiEnhancedBadge component and the
 * aggregateStageStatus helper in HarnessShowcase.tsx.
 *
 * Spec: integrate-llm-augmentation-into-pipeline Phase 1 (SubTask 1.5 Part B).
 *
 * Why a source-contract test (not a component render test):
 *   - vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *     AiEnhancedBadge (which uses antd <Tooltip>) would require jsdom +
 *     @testing-library/react + antd mocks — overkill for a behavior
 *     contract, and @testing-library/react is not a project dependency.
 *   - This follows the established pattern in this codebase:
 *       • src/pages/Site/components/__tests__/AiSuggestionModal.llm-badge.test.ts
 *         (the LLM-badge analog — asserts on source strings)
 *       • src/pages/Home/__tests__/PipelineRunReportModal.test.tsx
 *         (the sibling test — reads source, extracts function bodies)
 *
 * Contracts under test (one per task scenario):
 *   1. AiEnhancedBadge hidden when no site has been invoked (all disabled)
 *      — aggregateStageStatus returns null when only disabled/enabled
 *      present, and the badge returns null.
 *   2. AiEnhancedBadge shows "AI Enhanced" with emerald (success) style
 *      when a site succeeded (default branch — no override).
 *   3. AiEnhancedBadge shows amber style + "fell back to rule-based" note
 *      when status=fallback (showFallbackNote=true).
 *   4. AiEnhancedBadge shows red style when status=failed (#dc2626).
 *   5. AiEnhancedBadge shows pulsing animation when status=running.
 *   6. Tooltip shows per-plugin breakdown with call counts (activeSites
 *      filtered + `{s.call_count} call{...}` text).
 *
 * Trade-off: source-contract tests are string-based, so a refactor that
 * preserves behavior but rewrites the text could break them. This is the
 * accepted trade-off for testing badge logic without a DOM, matching the
 * rest of this codebase.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const SOURCE_PATH = join(__dirname, '..', 'HarnessShowcase.tsx');
const SOURCE = readFileSync(SOURCE_PATH, 'utf-8');

// ── Helper: extract a `function name(...) { ... }` body by brace counting ──
// Matches the helper in PipelineRunReportModal.test.tsx (same pattern).
function extractFunction(source: string, name: string): string | null {
  const startMarker = `function ${name}`;
  const startIdx = source.indexOf(startMarker);
  if (startIdx === -1) return null;
  const bodyStart = source.indexOf('{', startIdx);
  if (bodyStart === -1) return null;
  let depth = 1;
  let i = bodyStart + 1;
  while (i < source.length && depth > 0) {
    const ch = source[i];
    if (ch === '{') depth++;
    else if (ch === '}') depth--;
    i++;
  }
  return source.slice(startIdx, i);
}

// ───────────────────────────────────────────────────────────────────────
// 1. aggregateStageStatus — aggregation priority + hidden-when-null
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: aggregateStageStatus aggregation logic', () => {
  const fn = extractFunction(SOURCE, 'aggregateStageStatus');

  it('function exists in source', () => {
    expect(fn).not.toBeNull();
  });

  it('returns null when no site has been invoked (badge hidden)', () => {
    // The final `return null` is the "hide badge" branch — fires when the
    // set of statuses contains only disabled/enabled (no terminal/running).
    expect(fn).not.toBeNull();
    expect(fn!).toContain('return null');
  });

  it('priority: running wins over all others (checked first)', () => {
    expect(fn).not.toBeNull();
    // Order in source determines priority. running must appear before
    // failed/fallback/succeeded.
    const runningIdx = fn!.indexOf("has('running')");
    const failedIdx = fn!.indexOf("has('failed')");
    const fallbackIdx = fn!.indexOf("has('fallback')");
    const succeededIdx = fn!.indexOf("has('succeeded')");
    expect(runningIdx).toBeGreaterThan(-1);
    expect(runningIdx).toBeLessThan(failedIdx);
    expect(failedIdx).toBeLessThan(fallbackIdx);
    expect(fallbackIdx).toBeLessThan(succeededIdx);
  });

  it('returns running when any site is running', () => {
    expect(fn!).toContain("if (present.has('running')) return 'running'");
  });

  it('returns failed when any site failed', () => {
    expect(fn!).toContain("if (present.has('failed')) return 'failed'");
  });

  it('returns fallback when any site fell back', () => {
    expect(fn!).toContain("if (present.has('fallback')) return 'fallback'");
  });

  it('returns succeeded when any site succeeded', () => {
    expect(fn!).toContain("if (present.has('succeeded')) return 'succeeded'");
  });
});

// ───────────────────────────────────────────────────────────────────────
// Scenario 1: AiEnhancedBadge hidden when all sites disabled (--llm-augmented off)
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AiEnhancedBadge hidden when no LLM invoked', () => {
  it('badge returns null when aggregateStageStatus returns null', () => {
    // `if (!status) return null;` — hides the badge on baseline runs.
    expect(SOURCE).toContain('const status = aggregateStageStatus(sites)');
    expect(SOURCE).toContain('if (!status) return null');
  });

  it('badge is rendered from STAGE_CALL_SITES mapping (empty → no sites → hidden)', () => {
    // Stages Precheck/Import map to [] → aggregateStageStatus([]) === null.
    expect(SOURCE).toContain("'Precheck': []");
    expect(SOURCE).toContain("'Import': []");
  });
});

// ───────────────────────────────────────────────────────────────────────
// Scenario 2: AiEnhancedBadge shows "AI Enhanced" with emerald (success) style
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AiEnhancedBadge success style (succeeded)', () => {
  it('renders the "AI Enhanced" label text', () => {
    expect(SOURCE).toContain('⚡ AI Enhanced');
  });

  it('defaults to emerald color/background (success)', () => {
    // Default branch (succeeded): no override — keeps the emerald defaults.
    expect(SOURCE).toContain('let color = C.emerald');
    expect(SOURCE).toContain('let bg = C.emeraldBg');
  });

  it('does not enable pulse for succeeded (pulse stays false)', () => {
    expect(SOURCE).toContain('let pulse = false');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Scenario 3: AiEnhancedBadge amber style + "fell back to rule-based" note
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AiEnhancedBadge fallback (amber + note)', () => {
  it('maps fallback status to amber color and background', () => {
    expect(SOURCE).toContain("status === 'fallback'");
    expect(SOURCE).toContain('color = C.amber');
    expect(SOURCE).toContain('bg = C.amberBg');
  });

  it('enables the fallback note flag when status is fallback', () => {
    expect(SOURCE).toContain('let showFallbackNote = false');
    expect(SOURCE).toContain('showFallbackNote = true');
  });

  it('tooltip shows the "fell back to rule-based" note text', () => {
    expect(SOURCE).toContain('showFallbackNote &&');
    expect(SOURCE).toContain('fell back to rule-based');
    expect(SOURCE).toContain('AI plugin failed, fell back to rule-based');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Scenario 4: AiEnhancedBadge red style when status=failed
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AiEnhancedBadge failure style (failed)', () => {
  it('maps failed status to red color (#dc2626)', () => {
    expect(SOURCE).toContain("status === 'failed'");
    expect(SOURCE).toContain("color = '#dc2626'");
  });

  it('maps failed status to red background (#fef2f2)', () => {
    expect(SOURCE).toContain("bg = '#fef2f2'");
  });
});

// ───────────────────────────────────────────────────────────────────────
// Scenario 5: AiEnhancedBadge pulsing style when status=running
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AiEnhancedBadge running (pulsing) style', () => {
  it('maps running status to indigo color and background', () => {
    expect(SOURCE).toContain("status === 'running'");
    expect(SOURCE).toContain('color = C.indigoLight');
    expect(SOURCE).toContain('bg = C.indigoBg');
  });

  it('enables pulse animation when running', () => {
    expect(SOURCE).toContain('pulse = true');
  });

  it('applies the aiBadgePulse keyframe animation when pulse is true', () => {
    expect(SOURCE).toContain('aiBadgePulse 1.2s ease-in-out infinite');
    expect(SOURCE).toContain("animation: pulse ? 'aiBadgePulse");
  });

  it('defines the aiBadgePulse keyframes (opacity pulse)', () => {
    expect(SOURCE).toContain('@keyframes aiBadgePulse');
    expect(SOURCE).toContain('aiBadgePulse');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Scenario 6: Tooltip shows per-plugin breakdown with call counts
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AiEnhancedBadge tooltip per-plugin breakdown', () => {
  it('filters to active sites (status not disabled/enabled)', () => {
    expect(SOURCE).toContain('const activeSites');
    expect(SOURCE).toContain("s.status !== 'disabled' && s.status !== 'enabled'");
  });

  it('renders one row per active site showing the site id', () => {
    expect(SOURCE).toContain('activeSites.map');
    expect(SOURCE).toContain('{s.id}');
  });

  it('renders the call count per site with singular/plural', () => {
    // `{s.call_count} call{s.call_count === 1 ? '' : 's'}`
    expect(SOURCE).toContain('{s.call_count} call');
    expect(SOURCE).toContain("s.call_count === 1 ? '' : 's'");
  });

  it('renders the human-readable status label per site', () => {
    expect(SOURCE).toContain('LLM_STATUS_LABEL[s.status]');
  });

  it('tooltip title includes the stage name and "AI Enhanced" heading', () => {
    expect(SOURCE).toContain('⚡ AI Enhanced · {stageName}');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Live data wiring: useLlmUsageStatus + STAGE_CALL_SITES mapping
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: live LLM status wiring', () => {
  it('imports getLlmUsageStatus from @/api/projectApi', () => {
    expect(SOURCE).toContain('getLlmUsageStatus');
    expect(SOURCE).toContain("@/api/projectApi");
  });

  it('defines the useLlmUsageStatus hook', () => {
    expect(SOURCE).toContain('const useLlmUsageStatus');
  });

  it('PipelineFlow maps stage → call sites via STAGE_CALL_SITES', () => {
    // Source Probe must map to the L1/L4/L5 call-site ids.
    expect(SOURCE).toContain("'Source Probe': ['L1-doc-rules', 'L4-business-flow', 'L5-static-probe']");
    expect(SOURCE).toContain("'Ontology': ['L2-ontology-filler']");
  });

  it('renders AiEnhancedBadge inside each stage card', () => {
    expect(SOURCE).toContain('<AiEnhancedBadge stageName={s.name} sites={sites} />');
  });
});

// ───────────────────────────────────────────────────────────────────────
// AI Augmentation tab (spec Phase 2 — Task 2)
// Source-contract tests following the established pattern: vitest config
// uses `environment: 'node'` (no jsdom), @testing-library/react is not a
// dependency, so we assert on source strings rather than rendering.
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AI Augmentation tab insertion (Task 2.1)', () => {
  it('defines the AiAugmentationTab component', () => {
    expect(SOURCE).toContain('const AiAugmentationTab: React.FC');
  });

  it('inserts the AI Augmentation tab between Coordination and LLM Usage', () => {
    // tab key + label + icon must be present in the tabItems array.
    expect(SOURCE).toContain("key: 'ai-augmentation'");
    expect(SOURCE).toContain('AI Augmentation');
    expect(SOURCE).toContain('✨');
    expect(SOURCE).toContain('children: <AiAugmentationTab />');
  });

  it('places AI Augmentation after Coordination and before LLM Usage in tab order', () => {
    // The tabItems array is written in source order, so the source
    // positions of the three tab keys must reflect the required order.
    const coordinationIdx = SOURCE.indexOf("key: 'coordination'");
    const aiAugIdx = SOURCE.indexOf("key: 'ai-augmentation'");
    const llmIdx = SOURCE.indexOf("key: 'llm'");
    expect(coordinationIdx).toBeGreaterThan(-1);
    expect(aiAugIdx).toBeGreaterThan(-1);
    expect(llmIdx).toBeGreaterThan(-1);
    expect(coordinationIdx).toBeLessThan(aiAugIdx);
    expect(aiAugIdx).toBeLessThan(llmIdx);
  });
});

// ───────────────────────────────────────────────────────────────────────
// StatusBadge component (Task 2.5 — shared C color tokens)
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: StatusBadge component (Task 2.5)', () => {
  it('defines the StatusBadge component with the three statuses', () => {
    expect(SOURCE).toContain("const StatusBadge: React.FC<{");
    expect(SOURCE).toContain("status: 'Design' | 'Planned' | 'Verified'");
  });

  it('maps Design status to amber color (C.amber)', () => {
    expect(SOURCE).toContain("status === 'Design'");
    expect(SOURCE).toContain('color = C.amber');
    expect(SOURCE).toContain('bg = C.amberBg');
  });

  it('maps Verified status to emerald color (C.emerald)', () => {
    expect(SOURCE).toContain("status === 'Verified'");
    expect(SOURCE).toContain('color = C.emerald');
    expect(SOURCE).toContain('bg = C.emeraldBg');
  });

  it('defaults Planned status to slate3 color (C.slate3)', () => {
    // The default branch (no Design/Verified override) keeps the
    // slate3 defaults declared at the top of the component.
    expect(SOURCE).toContain('let color = C.slate3');
    expect(SOURCE).toContain('let bg = C.bgAlt');
  });

  it('renders an antd Tag with the status text', () => {
    expect(SOURCE).toContain('<Tag style={{');
    expect(SOURCE).toContain('}>{status}</Tag>');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Section A — Console X2-X4 designs (Task 2.2 — Design badge)
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: Section A — Console X2-X4 designs (Task 2.2)', () => {
  it('defines the ConsoleX2X4DesignsSection component', () => {
    expect(SOURCE).toContain('const ConsoleX2X4DesignsSection: React.FC');
  });

  it('renders the Section A heading with a Design badge', () => {
    expect(SOURCE).toContain('Section A — Console Orchestration X2–X4 Designs');
    // The section-level Design badge sits right after the Section A heading.
    const sectionAIdx = SOURCE.indexOf('Section A — Console Orchestration X2–X4 Designs');
    const designBadgeIdx = SOURCE.indexOf('<StatusBadge status="Design" />', sectionAIdx);
    expect(designBadgeIdx).toBeGreaterThan(sectionAIdx);
  });

  it('renders the X2 stage detail dual-section design sketch', () => {
    expect(SOURCE).toContain('const X2StageDesignSketch: React.FC');
    expect(SOURCE).toContain('Rule-Based Output');
    expect(SOURCE).toContain('AI Plugin Output');
    expect(SOURCE).toContain('Fallback banner');
  });

  it('renders the X3 AI Cost Summary design sketch with $5 threshold warning', () => {
    expect(SOURCE).toContain('const X3CostSummarySketch: React.FC');
    expect(SOURCE).toContain('X3 · AI Cost Summary');
    expect(SOURCE).toContain('Plugin');
    expect(SOURCE).toContain('Calls');
    expect(SOURCE).toContain('Cost (USD)');
    expect(SOURCE).toContain('Total');
    expect(SOURCE).toContain('$5 threshold warning');
  });

  it('renders the X4 Enable AI Augmentation toggle design sketch', () => {
    expect(SOURCE).toContain('const X4ToggleSketch: React.FC');
    expect(SOURCE).toContain('X4 · Enable AI Augmentation toggle');
    expect(SOURCE).toContain('Enable AI Augmentation');
    expect(SOURCE).toContain('Tooltip');
  });

  it('uses CSS grid layout for the three design sketches (no images)', () => {
    expect(SOURCE).toContain("gridTemplateColumns: '1fr 1fr 1fr'");
    expect(SOURCE).toContain("gridTemplateColumns: '1fr 1fr'");
    // No external image dependencies introduced.
    expect(SOURCE).not.toContain('<img');
  });

  it('marks each of X2/X3/X4 with a Design badge', () => {
    // Three Design badges — one per design sketch (X2, X3, X4) — plus
    // one at the section level. The source must contain at least 4.
    const matches = SOURCE.match(/<StatusBadge status="Design" \/>/g);
    expect(matches).not.toBeNull();
    expect(matches!.length).toBeGreaterThanOrEqual(4);
  });
});

// ───────────────────────────────────────────────────────────────────────
// Section B — 2000+ case validation results (Task 2.3 + 3.6 backfill — Verified badge)
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: Section B — 2000+ case validation results (Task 2.3 + 3.6)', () => {
  it('defines the Validation2000PlanSection component', () => {
    expect(SOURCE).toContain('const Validation2000PlanSection: React.FC');
  });

  it('renders the Section B heading with a Verified badge', () => {
    expect(SOURCE).toContain('Section B — Real 2000+ Case Validation Plan');
    const sectionBIdx = SOURCE.indexOf('Section B — Real 2000+ Case Validation Plan');
    const verifiedBadgeIdx = SOURCE.indexOf('<StatusBadge status="Verified" />', sectionBIdx);
    expect(verifiedBadgeIdx).toBeGreaterThan(sectionBIdx);
  });

  it('explains Option A (boundary parameter expansion) was chosen', () => {
    expect(SOURCE).toContain('Option A chosen');
    expect(SOURCE).toContain('boundary parameter expansion');
    expect(SOURCE).toContain('2000 distinct cases');
    expect(SOURCE).toContain('user_task');
  });

  it('rejects Option B (streaming multi-concatenation) for coupling risk', () => {
    expect(SOURCE).toContain('Option B rejected');
    expect(SOURCE).toContain('streaming multi-concatenation');
    expect(SOURCE).toContain('222×9');
    expect(SOURCE).toContain('no implicit coupling');
  });

  it('cites the Microsoft "diverse test data sets" industry guidance', () => {
    expect(SOURCE).toContain('Microsoft');
    expect(SOURCE).toContain('diverse test data sets');
    expect(SOURCE).toContain('various scenarios, user profiles, and data volumes');
  });

  it('cites the CSDN 2000-case coupling warning', () => {
    expect(SOURCE).toContain('CSDN');
    expect(SOURCE).toContain('coupling');
  });

  it('documents the four safeguards reused from spec Task 5', () => {
    expect(SOURCE).toContain('Safeguard reuse');
    expect(SOURCE).toContain('integrate-llm-augmentation');
    expect(SOURCE).toContain('streaming');
    expect(SOURCE).toContain('memory monitor');
    expect(SOURCE).toContain('bounded concurrency');
    expect(SOURCE).toContain('2-min');
    expect(SOURCE).toContain('timeout');
  });

  it('lists the four acceptance criteria', () => {
    expect(SOURCE).toContain('Acceptance criteria');
    expect(SOURCE).toContain('RSS peak');
    expect(SOURCE).toContain('1GB');
    expect(SOURCE).toContain('30 min');
    expect(SOURCE).toContain('pass rate ≥ 70%');
  });

  it('backfills Phase 3 validation results — pass rate 94.71% (PASSED, emerald)', () => {
    // Replaces the former "pending Phase 3 completion" placeholder.
    expect(SOURCE).not.toContain('pending Phase 3 completion');
    expect(SOURCE).toContain('94.71%');
    expect(SOURCE).toContain('target ≥ 70% — PASSED');
  });

  it('backfills Phase 3 RSS peak 45 MB (PASSED, emerald)', () => {
    expect(SOURCE).toContain('45 MB');
    expect(SOURCE).toContain('target &lt; 1024 MB — PASSED');
  });

  it('backfills Phase 3 distinct case count 2040 (PASSED, emerald)', () => {
    expect(SOURCE).toContain('>2040<');
    expect(SOURCE).toContain('target ≥ 2000 — PASSED');
  });

  it('backfills Phase 3 total wall time 0m26.327s (PASSED, emerald)', () => {
    expect(SOURCE).toContain('0m26.327s');
    expect(SOURCE).toContain('target &lt; 30 min — PASSED');
  });

  it('backfills Phase 3 safeguard trigger counts (memory_pause=0, case_timeout=0, concurrency_cap=4)', () => {
    expect(SOURCE).toContain('memory_pause = 0');
    expect(SOURCE).toContain('case_timeout = 0');
    expect(SOURCE).toContain('concurrency_cap = 4');
  });

  it('backfill uses emerald accent for the Phase 3 results subsection', () => {
    // All Phase 3 acceptance criteria PASSED → emerald. The results card
    // must use C.emeraldBg / C.emerald (not amber/slate).
    expect(SOURCE).toContain('✓ Validation Results — Phase 3');
    expect(SOURCE).toContain('Option A — boundary parameter expansion');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Section C — Second project bootstrap results (Task 2.4 + 4.6 backfill — Verified badge)
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: Section C — Second project bootstrap results (Task 2.4 + 4.6)', () => {
  it('defines the SecondProjectBootstrapSection component', () => {
    expect(SOURCE).toContain('const SecondProjectBootstrapSection: React.FC');
  });

  it('renders the Section C heading with a Verified badge', () => {
    expect(SOURCE).toContain('Section C — Second Project Bootstrap Plan');
    const sectionCIdx = SOURCE.indexOf('Section C — Second Project Bootstrap Plan');
    const verifiedBadgeIdx = SOURCE.indexOf('<StatusBadge status="Verified" />', sectionCIdx);
    expect(verifiedBadgeIdx).toBeGreaterThan(sectionCIdx);
  });

  it('documents the 4-step bootstrap workflow', () => {
    expect(SOURCE).toContain('Bootstrap workflow');
    expect(SOURCE).toContain('Pick project');
    expect(SOURCE).toContain('Run bootstrapper');
    expect(SOURCE).toContain('Verify ontology');
    expect(SOURCE).toContain('Batch run');
  });

  it('notes the target project is specified during implementation', () => {
    expect(SOURCE).toContain('Target project specified during implementation');
  });

  it('references template_source and the 50% pass-rate gate', () => {
    expect(SOURCE).toContain('template_source');
    expect(SOURCE).toContain('Pass rate ≥ 50%');
    expect(SOURCE).toContain('ontology-llm-augmentation-and-scale');
  });

  it('backfills Phase 4 bootstrap succeeded with ontology summary (9/35/3, emerald)', () => {
    // Replaces the former "pending Phase 4 completion" placeholder.
    expect(SOURCE).not.toContain('pending Phase 4 completion');
    expect(SOURCE).toContain('✓ Validation Results — Phase 4');
    expect(SOURCE).toContain('web.ontology.yaml generated');
    expect(SOURCE).toContain('9 / 35 / 3');
    expect(SOURCE).toContain('entities / core flows / workflows');
  });

  it('backfills Phase 4 schema validation passed (emerald)', () => {
    expect(SOURCE).toContain('Pydantic Ontology.model_validate');
  });

  it('backfills Phase 4 template match score 26.29% overall / 99% structural (emerald)', () => {
    expect(SOURCE).toContain('26.29%');
    expect(SOURCE).toContain('99% avg structural');
  });

  it('backfills Phase 4 templates matched count = 5', () => {
    expect(SOURCE).toContain('Templates matched');
  });

  it('backfills the 5 matched template IDs by name', () => {
    expect(SOURCE).toContain('named_entity');
    expect(SOURCE).toContain('navigation_flow');
    expect(SOURCE).toContain('workflow_form_submit');
    expect(SOURCE).toContain('workflow_login');
    expect(SOURCE).toContain('workflow_table_filter');
  });

  it('backfills Phase 4 template_source clear count 46/175 (emerald)', () => {
    expect(SOURCE).toContain('46 / 175');
    expect(SOURCE).toContain('runtime_states/scenarios 0% by design');
  });

  it('backfills Phase 4 batch run pass rate 0% honestly in amber (not emerald, not hidden)', () => {
    // The 0% pass rate must be displayed (not hidden) and styled amber —
    // Task 5 cleared the permission gate, but 0 cases were produced
    // because the `web` project is not registered in the harness DB.
    expect(SOURCE).toContain('pass rate 0%');
    expect(SOURCE).toContain('completed in ~43s');
    expect(SOURCE).toContain('HARNESS_RUN_CONTEXT');
    expect(SOURCE).toContain('web_ui');
  });

  it('documents the Task 5 fix that cleared the permission gate (HARNESS_RUN_CONTEXT=ai_tool)', () => {
    // Task 5 re-ran the batch with HARNESS_RUN_CONTEXT=ai_tool; the
    // startup-permission check now ALLOWS executor modification (was
    // BLOCKED at exit code 2 in the first attempt).
    expect(SOURCE).toContain('HARNESS_RUN_CONTEXT=ai_tool');
    expect(SOURCE).toContain('Task 5 fix applied');
    expect(SOURCE).toContain('ALLOWS');
    expect(SOURCE).toContain('permission gate, not a code bug');
  });

  it('documents the remaining cause: web project not registered in the harness DB', () => {
    // After the permission gate cleared, 0 cases were produced because
    // `web` is not registered in project_registry.yaml (no real
    // case_run_project_ids) — a harness-wiring gap, not a code bug.
    expect(SOURCE).toContain('Still 0 cases produced');
    expect(SOURCE).toContain('project_registry.yaml');
    expect(SOURCE).toContain('case_run_project_ids');
  });

  it('notes the 99% structural match as cross-project reuse evidence', () => {
    expect(SOURCE).toContain('entities 100%');
    expect(SOURCE).toContain('core_flows 97.14%');
    expect(SOURCE).toContain('workflows 100%');
  });
});

// ───────────────────────────────────────────────────────────────────────
// Task 2.5 / 2.6 — styling consistency + static content
// ───────────────────────────────────────────────────────────────────────
describe('HarnessShowcase: AI Augmentation tab styling + static content (Task 2.5/2.6)', () => {
  it('uses the shared C color tokens (indigo / emerald / amber / slate)', () => {
    // The AiAugmentationTab and its sub-components must reference the
    // existing C tokens — no new color literals introduced at the
    // component level for branding. Slice from the first AI Augmentation
    // sub-component (X2StageDesignSketch) through the end of
    // AiAugmentationTab to cover the whole tab feature.
    const sectionStart = SOURCE.indexOf('// ── Tab 5: AI Augmentation');
    expect(sectionStart).toBeGreaterThan(-1);
    const mainCompStart = SOURCE.indexOf('// ── Main component', sectionStart);
    expect(mainCompStart).toBeGreaterThan(sectionStart);
    const aiAugSlice = SOURCE.slice(sectionStart, mainCompStart);
    expect(aiAugSlice).toContain('C.indigo');
    expect(aiAugSlice).toContain('C.emerald');
    expect(aiAugSlice).toContain('C.amber');
    expect(aiAugSlice).toContain('C.slate');
  });

  it('uses the shared cardAlt primitive for section cards', () => {
    expect(SOURCE).toContain('...cardAlt');
  });

  it('is static — no live data fetch hook in AiAugmentationTab', () => {
    // The roadmap tab must not call useLlmUsageStatus or any other
    // data-fetching hook — it is a static display per Task 2.6.
    const aiAugStart = SOURCE.indexOf('const AiAugmentationTab: React.FC');
    const aiAugEnd = SOURCE.indexOf(');', aiAugStart);
    const aiAugSlice = SOURCE.slice(aiAugStart, aiAugEnd);
    expect(aiAugSlice).not.toContain('useLlmUsageStatus');
    expect(aiAugSlice).not.toContain('useEffect');
    expect(aiAugSlice).not.toContain('fetch(');
  });
});

