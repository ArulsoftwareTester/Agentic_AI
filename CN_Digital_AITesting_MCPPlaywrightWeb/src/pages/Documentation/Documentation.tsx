import { useState, useEffect, useRef, useCallback } from 'react';
import styles from './index.module.less';

interface FeatureCategory {
  id: string;
  icon: string;
  name: string;
  shortName: string;
}

interface SpecRef {
  name: string;
}

interface FeatureData {
  id: string;
  icon: string;
  name: string;
  completed: number;
  total: number;
  overview: string;
  capabilities: string[];
  architecture?: string;
  specs: SpecRef[];
  extraContent?: React.ReactNode;
}

const CATEGORIES: FeatureCategory[] = [
  { id: 'variable-management', icon: 'fas fa-exchange-alt', name: 'Variable Management System', shortName: 'Variable Mgmt' },
  { id: 'data-structure-flow', icon: 'fas fa-database', name: 'Data Structure & Data Flow', shortName: 'Data Structure' },
  { id: 'step-lock', icon: 'fas fa-lock', name: 'Step Lock System', shortName: 'Step Lock' },
  { id: 'execution-scenarios', icon: 'fas fa-cogs', name: 'Execution Scenarios & Architecture', shortName: 'Execution' },
  { id: 'nl-step-template', icon: 'fas fa-file-alt', name: 'WriteBack & Step Solidification', shortName: 'WriteBack' },
  { id: 'execution-trace', icon: 'fas fa-search', name: 'Execution Trace & Debug Info', shortName: 'Trace & Debug' },
  { id: 'security-auth', icon: 'fas fa-shield-alt', name: 'Security & Authentication', shortName: 'Security' },
  { id: 'cicd-cli', icon: 'fas fa-terminal', name: 'CI/CD & CLI Integration', shortName: 'CI/CD & CLI' },
  { id: 'job-system-reliability', icon: 'fas fa-heartbeat', name: 'Job System & Reliability', shortName: 'Job & Reliability' },
  { id: 'simulation-test-suite', icon: 'fas fa-vial', name: 'Simulation Test Suite', shortName: 'Sim Tests' },
  { id: 'orchestrator', icon: 'fas fa-robot', name: 'Orchestrator Engine', shortName: 'Orchestrator' },
  { id: 'mcp-waiting-strategy', icon: 'fas fa-hourglass-half', name: 'MCP Tool Waiting Strategy', shortName: 'Wait Strategy' },
  { id: 'runtime-optimization', icon: 'fas fa-bolt', name: 'Runtime Optimization & Pipeline Prefetch', shortName: 'Runtime Opt' },
  { id: 'batch-run-scheduling', icon: 'fas fa-project-diagram', name: 'Batch Run Scheduling Mechanism', shortName: 'Batch Scheduling' },
  { id: 'browser-session-management', icon: 'fas fa-window-restore', name: 'Browser Session Pool & Crash Recovery', shortName: 'Browser Session' },
  { id: 'self-healing-portability', icon: 'fas fa-shield-heart', name: 'Self-Healing Engine & Script Portability', shortName: 'Self-Heal & Portability' },
  { id: 'login-architecture', icon: 'fas fa-sign-in-alt', name: 'Login Strategy Router & Authentication', shortName: 'Login Router' },
  { id: 'extensibility-architecture', icon: 'fas fa-puzzle-piece', name: 'Extensibility & New Project Onboarding', shortName: 'Extensibility' },
  { id: 'recorder-accuracy-locator', icon: 'fas fa-crosshairs', name: 'Recorder Accuracy & Semantic Locator', shortName: 'Recorder & Locator' },
  { id: 'v6-architecture', icon: 'fas fa-shield-halved', name: 'V6 — 9 Surgical Cuts for Stability', shortName: 'V6 Stability' },
  { id: 'v7-outlook', icon: 'fas fa-recycle', name: 'V7 — Cross-Project Reuse Outlook', shortName: 'V7 Reuse' },
  { id: 'v8-shared-helpers', icon: 'fas fa-cubes', name: 'V8 — Shared Helpers Dedup & Seamless Wiring', shortName: 'V8 Shared' },
  { id: 'ui-drift-detection', icon: 'fas fa-satellite-dish', name: 'UI Drift Detection & DOM Snapshot Store', shortName: 'Drift Detection' },
  { id: 'scenario-catalog-v2', icon: 'fas fa-layer-group', name: 'Scenario Catalog v2 — Diversity Expansion', shortName: 'Catalog v2' },
  { id: 'stage-contract-gates', icon: 'fas fa-door-closed', name: 'Stage Contract Gates — Fail-Fast Boundary Validation', shortName: 'Contract Gates' },
];

const FEATURES: FeatureData[] = [
  {
    id: 'variable-management',
    icon: 'fas fa-exchange-alt',
    name: 'Variable Management System',
    completed: 4,
    total: 9,
    overview: 'V3.0 Unified Three-Phase Variable Architecture (replaces deprecated VariablePool). Variables are resolved through a strict Edit → PreExec → Exec → PostExec pipeline: Phase 0 (Edit) stores In/Out contracts only; Phase 1 (PreExec) generates RunGuid, resolves Out→In dependencies, and builds ResolvedValueMap; Phase 2 (Exec) is a pure consumer using the ResolvedValueMap; Phase 3 (PostExec) is read-only for variables — only user-initiated WriteBack can modify.',
    capabilities: [
      'V3.0 Three-Phase Governance: Edit → PreExec → Exec → PostExec',
      'In/Out parameter contracts with runtime value capture',
      'Out-before-In dependency resolution within same step',
      'Builtin variable detection ({Random}, {datetime}, {timestamp}) resolved in PreExec only',
      'ResolvedValueMap: per-RunGuid immutable resolution result (replaces VariablePool)',
      'Phase 2 Exec is pure consumer — no DB queries, no builtin computation',
      'Phase 3 PostExec is read-only — only WriteBack can mutate (on RunHistory copy)',
    ],
    architecture: 'Phase 0 Edit (Contract Definition) → Phase 1 PreExec (Variable Resolution + ResolvedValueMap) → Phase 2 Exec (Pure Consumer) → Phase 3 PostExec (Read-Only + WriteBack)',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* V3.0 Architecture Diagram */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-project-diagram" style={{ marginRight: 4 }} />V3.0 Unified Three-Phase Architecture
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {/* Phase 0 */}
            <div style={{ background: 'rgba(255,255,255,0.06)', border: '1px solid rgba(255,255,255,0.12)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#8c8c8c', marginBottom: 4 }}>
                <i className="fas fa-edit" style={{ marginRight: 6 }} />Phase 0: Edit — Variable Contract Definition
              </div>
              <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
                Stores facts only: UserVarName, In/Out, OriginalValue, ContainsBuiltin. No value computation, no RunGuid generation.
              </div>
            </div>
            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>
            {/* Phase 1 */}
            <div style={{ background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
                <i className="fas fa-cogs" style={{ marginRight: 6 }} />Phase 1: PreExec — Pre-processing + Variable Resolution
              </div>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(24,144,255,0.08)', borderRadius: 6, padding: '8px 10px' }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: '#69c0ff', marginBottom: 4 }}>1️⃣ Variable Pre-processing (Core)</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    Generate RunGuid → Collect VariableContracts → Sort (Out before In) →
                    Out: template resolution (builtin + var ref) → ResolvedValue →
                    In: take ResolvedValue from resolved Out →
                    Produce ResolvedValueMap (RunGuid → VarName → Value)
                  </div>
                </div>
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(24,144,255,0.08)', borderRadius: 6, padding: '8px 10px' }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: '#69c0ff', marginBottom: 4 }}>2️⃣ Execution Pre-processing</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    Route resolution → Step standardization → Variable replacement (using ResolvedValueMap) →
                    Payload construction → Workflow submission
                  </div>
                </div>
              </div>
            </div>
            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>
            {/* Phase 2 */}
            <div style={{ background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 4 }}>
                <i className="fas fa-play" style={{ marginRight: 6 }} />Phase 2: Exec — LLM Routing Execution
              </div>
              <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
                Login → Step parsing (StructuredArray + LLM) → MCP invocation (FunctionCalling) →
                Script generation (AIGeneratePlaywright) → Script execution → Result processing
              </div>
              <div style={{ marginTop: 6, fontSize: 10, color: '#ffc53d', background: 'rgba(255,197,61,0.1)', padding: '4px 8px', borderRadius: 4, display: 'inline-block' }}>
                ⚠️ Variable replacement completed in PreExec. Exec only consumes already-replaced values.
              </div>
            </div>
            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>
            {/* Phase 3 */}
            <div style={{ background: 'rgba(235,47,150,0.12)', border: '1px solid rgba(235,47,150,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#ff85c0', marginBottom: 6 }}>
                <i className="fas fa-flag-checkered" style={{ marginRight: 6 }} />Phase 3: PostExec — Post-processing
              </div>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(235,47,150,0.08)', borderRadius: 6, padding: '8px 10px' }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: '#ff85c0', marginBottom: 4 }}>1️⃣ Execution Post-processing</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    Generate GenPhase_TestScript → Restore MCP info → Generate locked step results →
                    Auto-lock PASS steps → Detect failure pattern → Zombie detection
                  </div>
                </div>
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(245,34,45,0.08)', borderRadius: 6, padding: '8px 10px' }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: '#ff7875', marginBottom: 4 }}>2️⃣ Variable Writeback Compliance</div>
                  <div style={{ fontSize: 10, lineHeight: 1.6 }}>
                    <span style={{ color: '#ff4d4f' }}>❌ PostExec writes ResolvedValue</span><br />
                    <span style={{ color: '#ff4d4f' }}>❌ Update LastRunGuid</span><br />
                    <span style={{ color: '#52c41a' }}>✅ WriteBack solidify step (user-initiated only)</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Iron Rules */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-gavel" style={{ marginRight: 8 }} />Iron Rules — V3.0 Three-Phase Variable Architecture
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {[
              { no: 1, title: 'Preprocessing is Bound to Run, Not Save', desc: 'No Run = no preprocessing. Save operations never trigger preprocessing. RunGuid is generated only when user clicks a Run button.', color: '#f5222d' },
              { no: 2, title: 'TestStepComplete / GenPhase_TestScript are Templates', desc: 'Runtime variable replacement NEVER modifies these template fields. Replacement results go to PreExecContext.TestStepComplete (non-Lock, memory) or LockTestCaseQueryEntity.TestScript (Lock, DB). Only human Save edits and Run From Start/Standard are legitimate write paths to TestStepComplete.', color: '#fa8c16' },
              { no: 3, title: 'All {XXX} are {UserVarName}, Unified via ResolvedValue', desc: 'Every placeholder in braces is treated as a UserVarName and resolved through the same ResolvedValue pipeline. No special-case parsing.', color: '#1890ff' },
              { no: 4, title: 'Global Variable Page is Read-Only', desc: 'No modification, no Reset, no adding temporary variables. Out variables are defined by contracts, not manual entry.', color: '#722ed1' },
              { no: 5, title: 'AI Agent Never Produces Out Variables Dynamically', desc: 'Out variable values are determined during preprocessing, not extracted from AI Agent execution results at runtime.', color: '#13c2c2' },
              { no: 6, title: 'WriteBack + Step Change → Must Run From Start', desc: 'After WriteBack solidifies steps, any step edit clears IsWriteBackCompleted and forces Run From Start to re-standardize.', color: '#52c41a' },
              { no: 7, title: 'PostExec is Read-Only for Variables', desc: 'PostExec must never write ResolvedValue and never update LastRunGuid. The only allowed mutation is user-initiated WriteBack (solidify step) on RunHistory copy only.', color: '#eb2f96' },
            ].map((rule) => (
              <div key={rule.no} style={{ display: 'flex', gap: 10, padding: 10, background: '#fff', borderRadius: 6, border: `1px solid ${rule.color}33` }}>
                <div style={{ minWidth: 32, height: 32, borderRadius: '50%', background: `${rule.color}15`, display: 'flex', alignItems: 'center', justifyContent: 'center', color: rule.color, fontWeight: 700, fontSize: 14 }}>
                  {rule.no}
                </div>
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: 12, color: '#333', marginBottom: 3 }}>{rule.title}</div>
                  <div style={{ fontSize: 11, color: '#666', lineHeight: 1.5 }}>{rule.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Phase Rules */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-layer-group" style={{ marginRight: 8 }} />Phase Rules — V3.0 Three-Phase Architecture (Edit → PreExec → Exec → PostExec)
          </h4>
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
            {/* Phase 0: Edit */}
            <div style={{ flex: 1, minWidth: 220 }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#8c8c8c', marginBottom: 8, padding: '6px 10px', background: '#fafafa', borderRadius: 4 }}>
                <i className="fas fa-edit" style={{ marginRight: 6 }} />Phase 0: Edit (Contract Definition)
              </div>
              {[
                ['D1', 'Stores facts only: UserVarName, In/Out, OriginalValue'],
                ['D2', 'No value computation, no RunGuid generation'],
                ['D3', 'Save ≠ Run — Save only persists contracts'],
                ['D4', 'SyncVariablesFromSteps detects ContainsBuiltin'],
              ].map(([id, desc]) => (
                <div key={id} style={{ display: 'flex', gap: 6, marginBottom: 4, fontSize: 11 }}>
                  <span style={{ minWidth: 24, fontWeight: 700, color: '#8c8c8c', fontFamily: 'monospace' }}>{id}</span>
                  <span style={{ color: '#555' }}>{desc}</span>
                </div>
              ))}
            </div>
            {/* Phase 1: PreExec */}
            <div style={{ flex: 1, minWidth: 280 }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#1890ff', marginBottom: 8, padding: '6px 10px', background: '#e6f7ff', borderRadius: 4 }}>
                <i className="fas fa-cogs" style={{ marginRight: 6 }} />Phase 1: PreExec (Variable Resolution)
              </div>
              {[
                ['R1', 'Bound to Run only — Save ≠ Run'],
                ['R2', 'Save contracts first, then preprocess from DB'],
                ['R3', 'Process Out before In within same step'],
                ['R4', 'Build dependency graph (Out→In) before resolution'],
                ['R5', 'Builtin variables computed on-the-fly (datetime, Random)'],
                ['R6', 'All {xxx} resolved via ResolvedValue'],
                ['R7', 'Persist ResolvedValue + LastRunGuid after preprocessing'],
                ['R8', 'Detect circular dependencies before resolution'],
              ].map(([id, desc]) => (
                <div key={id} style={{ display: 'flex', gap: 6, marginBottom: 4, fontSize: 11 }}>
                  <span style={{ minWidth: 24, fontWeight: 700, color: '#1890ff', fontFamily: 'monospace' }}>{id}</span>
                  <span style={{ color: '#555' }}>{desc}</span>
                </div>
              ))}
            </div>
            {/* Phase 2: Exec */}
            <div style={{ flex: 1, minWidth: 280 }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#52c41a', marginBottom: 8, padding: '6px 10px', background: '#f6ffed', borderRadius: 4 }}>
                <i className="fas fa-play" style={{ marginRight: 6 }} />Phase 2: Exec (Pure Consumer)
              </div>
              {[
                ['R9', 'Pure string replacement — no variable logic'],
                ['R10', 'No DB queries — all values from ResolvedValueMap'],
                ['R11', 'No builtin computation — already done in PreExec'],
                ['R12', 'Replace ALL {UserVarName} occurrences in step text'],
              ].map(([id, desc]) => (
                <div key={id} style={{ display: 'flex', gap: 6, marginBottom: 4, fontSize: 11 }}>
                  <span style={{ minWidth: 24, fontWeight: 700, color: '#52c41a', fontFamily: 'monospace' }}>{id}</span>
                  <span style={{ color: '#555' }}>{desc}</span>
                </div>
              ))}
              <div style={{ marginTop: 12, padding: '8px 10px', background: '#fffbe6', borderRadius: 4, border: '1px solid #ffe58f' }}>
                <div style={{ fontWeight: 600, fontSize: 11, color: '#d48806', marginBottom: 4 }}>
                  <i className="fas fa-exclamation-triangle" style={{ marginRight: 4 }} />Template Isolation Rules
                </div>
                {[
                  ['R13', 'TestCaseEntity.TestStepComplete = template (keep {vars})'],
                  ['R14', 'Replacement → PreExecContext (memory), not RunHistory field'],
                  ['R15', 'Never write replacement results back to TestCaseEntity'],
                  ['R16', 'GenPhase_TestScript = template, replacement → TestScript field'],
                ].map(([id, desc]) => (
                  <div key={id} style={{ display: 'flex', gap: 6, marginBottom: 3, fontSize: 11 }}>
                    <span style={{ minWidth: 24, fontWeight: 700, color: '#d48806', fontFamily: 'monospace' }}>{id}</span>
                    <span style={{ color: '#555' }}>{desc}</span>
                  </div>
                ))}
              </div>
            </div>
            {/* Phase 3: PostExec */}
            <div style={{ flex: 1, minWidth: 280 }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#eb2f96', marginBottom: 8, padding: '6px 10px', background: '#fff0f6', borderRadius: 4 }}>
                <i className="fas fa-flag-checkered" style={{ marginRight: 6 }} />Phase 3: PostExec (Post-processing)
              </div>
              {[
                ['P1', 'Generate GenPhase_TestScript (reverse replacement)'],
                ['P2', 'Restore MCP info from lock (PostExec_RestoreMCPInfo)'],
                ['P3', 'Generate locked step results'],
                ['P4', 'Auto-lock PASS steps (PostExec_AutoLockSteps)'],
                ['P5', 'Detect failure pattern (PostExec_DetectFailurePattern)'],
                ['P6', 'Zombie detection (PostExec_ZombieDetection)'],
              ].map(([id, desc]) => (
                <div key={id} style={{ display: 'flex', gap: 6, marginBottom: 4, fontSize: 11 }}>
                  <span style={{ minWidth: 24, fontWeight: 700, color: '#eb2f96', fontFamily: 'monospace' }}>{id}</span>
                  <span style={{ color: '#555' }}>{desc}</span>
                </div>
              ))}
              <div style={{ marginTop: 12, padding: '8px 10px', background: '#fff1f0', borderRadius: 4, border: '1px solid #ffa39e' }}>
                <div style={{ fontWeight: 600, fontSize: 11, color: '#f5222d', marginBottom: 4 }}>
                  <i className="fas fa-ban" style={{ marginRight: 4 }} />PostExec Variable Writeback Constraints
                </div>
                {[
                  ['❌', 'PostExec writes ResolvedValue'],
                  ['❌', 'Update LastRunGuid'],
                  ['✅', 'WriteBack solidify step (user-initiated only)'],
                ].map(([icon, desc]) => (
                  <div key={desc} style={{ display: 'flex', gap: 6, marginBottom: 3, fontSize: 11 }}>
                    <span style={{ minWidth: 20, fontWeight: 700, fontFamily: 'monospace' }}>{icon}</span>
                    <span style={{ color: icon === '✅' ? '#52c41a' : '#f5222d' }}>{desc}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Write Path Decision */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-pen-fancy" style={{ marginRight: 8 }} />Write Path Decision — Who Can Modify TestStepComplete?
          </h4>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: '#f6ffed' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Operation</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>TestCaseEntity</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>RunHistory</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>LockEntity</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Rule</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['Human Save (EditView)', '✅ Write', '✅ Sync all non-Lock', '—', 'Iron Rule 2 exception: only legitimate write path'],
                  ['Run From Start', '✅ Write', '✅ Write current', '—', 'Re-standardize → UpdateTestCaseEntitySteps=true'],
                  ['Run From Standard', '❌ No', '✅ Write current', '—', 'UpdateTestCaseEntitySteps=false'],
                  ['Runtime Var Replace', '❌ No', '❌ No', '✅ TestScript only', 'Iron Rule 2: templates never modified by replacement'],
                  ['WriteBack', '✅ Write', '—', '—', 'Copy from RunHistory to TestCase (after all pass)'],
                  ['Lock Var Replace', '❌ No', '❌ No', '✅ TestScript only', 'GenPhase_TestScript → TestScript (decoded+replaced)'],
                ].map(([op, tc, rh, le, rule], idx) => (
                  <tr key={op} style={{ background: idx % 2 === 0 ? '#fff' : '#f6ffed' }}>
                    <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>{op}</td>
                    <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', fontFamily: 'monospace', fontSize: 10 }}>{tc}</td>
                    <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', fontFamily: 'monospace', fontSize: 10 }}>{rh}</td>
                    <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', fontFamily: 'monospace', fontSize: 10 }}>{le}</td>
                    <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 10, color: '#666' }}>{rule}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Two-Phase Flow */}
        <div style={{ padding: 16, background: '#f9f0ff', borderRadius: 8, border: '1px solid #d3adf7' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#722ed1' }}>
            <i className="fas fa-exchange-alt" style={{ marginRight: 8 }} />V3.0 Three-Phase Flow — Edit → PreExec → Exec → PostExec
          </h4>
          <div style={{ fontSize: 12, fontFamily: 'monospace', lineHeight: 2.2, color: '#333' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span style={{ padding: '4px 12px', background: '#fafafa', borderRadius: 4, border: '1px solid #d9d9d9' }}>📝 Edit (Define Contracts)</span>
              <span style={{ color: '#999' }}>→</span>
              <span style={{ padding: '4px 12px', background: '#e6f7ff', borderRadius: 4, border: '1px solid #91d5ff' }}>🖱️ User clicks Run</span>
              <span style={{ color: '#999' }}>→</span>
              <span style={{ padding: '4px 12px', background: '#fff7e6', borderRadius: 4, border: '1px solid #ffd591' }}>🔑 Generate RunGuid</span>
              <span style={{ color: '#999' }}>→</span>
              <span style={{ padding: '4px 12px', background: '#f6ffed', borderRadius: 4, border: '1px solid #b7eb8f' }}>💾 Save Contracts</span>
              <span style={{ color: '#999' }}>→</span>
              <span style={{ padding: '4px 12px', background: '#f0f7ff', borderRadius: 4, border: '1px solid #d6e4ff' }}>⚙️ PreExec (Out→In)</span>
              <span style={{ color: '#999' }}>→</span>
              <span style={{ padding: '4px 12px', background: '#f9f0ff', borderRadius: 4, border: '1px solid #d3adf7' }}>▶️ Exec (pure replace)</span>
              <span style={{ color: '#999' }}>→</span>
              <span style={{ padding: '4px 12px', background: '#fff0f6', borderRadius: 4, border: '1px solid #ffadd2' }}>🏁 PostExec (post-process)</span>
            </div>
          </div>
          <div style={{ marginTop: 12, fontSize: 11, color: '#666', padding: '8px 12px', background: '#fff', borderRadius: 4 }}>
            <strong>Key Principle:</strong> Data flows forward only — Edit → PreExec → Exec → PostExec. PreExec is the single writer for ResolvedValue and LastRunGuid. Exec is a pure consumer. PostExec is read-only for variables. No backward data flow is permitted across phase boundaries.
          </div>
        </div>
      </div>
    ),
  },
  {
    id: 'data-structure-flow',
    icon: 'fas fa-database',
    name: 'Data Structure & Data Flow',
    completed: 2,
    total: 3,
    overview: 'Comprehensive audit of key data structures across 6 execution scenarios, ensuring data integrity from TestStepComplete through VariableContracts to RunHistory. Implements atomic exchange patterns and Suite isolation.',
    capabilities: [
      'TestStepComplete atomic exchange (backup → clear → standardize → rollback on failure)',
      'Dynamic auxiliary step count replacing hardcoded thresholds',
      'Suite-scoped VariablePool with namespace keys (suiteId_variableName)',
      'RunHistoryFactory for unified field mapping',
      'Feature Flag safety net for incremental deployment',
    ],
    architecture: 'TestStepComplete → Standardize → VariableContracts → RunHistory → VariablePool',
    specs: [],
  },
  {
    id: 'step-lock',
    icon: 'fas fa-lock',
    name: 'Step Lock System',
    completed: 3,
    total: 3,
    overview: 'Step Progressive Lock: run first, lock after pass, use locked script next time. The system ensures test step integrity through automatic locking, DB-based persistence, and correct lockedStepScript injection into the LLM routing payload.',
    capabilities: [
      'Auto-step-lock after successful execution (default: enabled)',
      'DB-based locking via LockTestCaseQueryEntity with 30-minute timeout',
      'Lock persistence across page refresh',
      'PostExec auto-lock for validated steps',
      'Concurrent write protection replacing static HashSet',
      'PopulateLockedStepScriptsAsync: inject locked scripts into testStepComplete JSON for LLM routing',
      'AIWithLockedRoute: partial lock support — locked steps use lockedStepScript, unlocked steps use MCPTool',
    ],
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* Iron Rules */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-gavel" style={{ marginRight: 8 }} />Iron Rules — Step Progressive Lock
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {[
              {
                no: 1,
                title: 'Lock is a Result, Not a Prerequisite',
                desc: 'Locking happens in PostExec (after run + pass). lockedStepScript is injected in PreExec (before next run). It is impossible for lockedStepScript to have a value during the first run.',
                icon: 'fas fa-arrow-right',
                color: '#f5222d',
              },
              {
                no: 2,
                title: 'lockedStepScript is the Only Routing Signal for Dify',
                desc: 'The LLM workflow checks only lockedStepScript: non-null → use locked script (skip MCPTool), null → use MCPTool. No other field influences this routing decision.',
                icon: 'fas fa-code-branch',
                color: '#fa8c16',
              },
              {
                no: 3,
                title: 'TestScript is Base64, lockedStepScript is Plaintext',
                desc: 'LockTestCaseQueryEntity.TestScript is stored as Base64. When injected into testStepComplete JSON, it must be decoded to plaintext — because testStepComplete as a whole is Base64-encoded, and inner fields should be plaintext.',
                icon: 'fas fa-key',
                color: '#722ed1',
              },
            ].map((rule) => (
              <div key={rule.no} style={{ display: 'flex', gap: 12, padding: 12, background: '#fff', borderRadius: 6, border: `1px solid ${rule.color}33` }}>
                <div style={{ minWidth: 36, height: 36, borderRadius: '50%', background: `${rule.color}15`, display: 'flex', alignItems: 'center', justifyContent: 'center', color: rule.color, fontWeight: 700, fontSize: 16 }}>
                  {rule.no}
                </div>
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: 13, color: '#333', marginBottom: 4 }}>
                    <i className={rule.icon} style={{ marginRight: 6, color: rule.color }} />
                    {rule.title}
                  </div>
                  <div style={{ fontSize: 12, color: '#666', lineHeight: 1.6 }}>{rule.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Lifecycle Timeline */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-timeline" style={{ marginRight: 8 }} />Lifecycle Timeline — First Run vs Second Run
          </h4>
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
            {/* First Run */}
            <div style={{ flex: 1, minWidth: 280, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #91d5ff' }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#1890ff', marginBottom: 8, paddingBottom: 6, borderBottom: '1px solid #e6f7ff' }}>
                <i className="fas fa-play" style={{ marginRight: 6 }} />1st Run — AIRoute
              </div>
              {[
                { phase: 'PreExec', action: 'No lock records → RouteType = AIRoute', color: '#999' },
                { phase: 'Exec', action: 'LLM generates scripts for ALL steps via MCPTool', color: '#fa8c16' },
                { phase: 'PostExec', action: 'Passed steps → AutoLock → LockTestCaseQueryEntity created', color: '#52c41a' },
                { phase: 'Result', action: 'lockedStepScript = null (not used this run)', color: '#999' },
              ].map((step, idx) => (
                <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 6, fontSize: 11 }}>
                  <span style={{ minWidth: 60, fontWeight: 600, color: step.color }}>{step.phase}</span>
                  <span style={{ color: '#555' }}>{step.action}</span>
                </div>
              ))}
            </div>
            {/* Second Run */}
            <div style={{ flex: 1, minWidth: 280, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #b7eb8f' }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#52c41a', marginBottom: 8, paddingBottom: 6, borderBottom: '1px solid #f6ffed' }}>
                <i className="fas fa-lock" style={{ marginRight: 6 }} />2nd Run — AIWithLockedRoute
              </div>
              {[
                { phase: 'PreExec', action: 'Detect locked steps → RouteType = AIWithLockedRoute', color: '#1890ff' },
                { phase: 'PreExec', action: 'ReplaceVariablesInLockScriptsAsync → update TestScript', color: '#722ed1' },
                { phase: 'PreExec', action: 'PopulateLockedStepScriptsAsync → inject into JSON', color: '#f5222d' },
                { phase: 'Exec', action: 'LLM Router: lockedStepScript≠null → locked script; =null → MCPTool', color: '#52c41a' },
              ].map((step, idx) => (
                <div key={idx} style={{ display: 'flex', gap: 8, marginBottom: 6, fontSize: 11 }}>
                  <span style={{ minWidth: 60, fontWeight: 600, color: step.color }}>{step.phase}</span>
                  <span style={{ color: '#555' }}>{step.action}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Data Flow Key Nodes */}
        <div style={{ padding: 16, background: '#f9f0ff', borderRadius: 8, border: '1px solid #d3adf7', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#722ed1' }}>
            <i className="fas fa-database" style={{ marginRight: 8 }} />Data Flow Key Nodes
          </h4>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse', minWidth: 600 }}>
              <thead>
                <tr style={{ background: '#f9f0ff' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Stage</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Source</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Target</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Timing</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['AutoLock', 'TestCaseRunResultEntity (passed steps)', 'LockTestCaseQueryEntity (IsStepLock=true)', 'PostExec — after this run ends'],
                  ['Variable Replace', 'GenPhase_TestScript (template with {vars})', 'TestScript (base64, vars replaced)', 'PreExec — before next run'],
                  ['Script Injection', 'LockTestCaseQueryEntity.TestScript (base64)', 'TestCaseSteps.lockedStepScript (plaintext)', 'PreExec — after var replace, before LLM routing'],
                  ['LLM Routing', 'TestCaseSteps.lockedStepScript', 'Locked script vs MCPTool decision', 'LLM routing execution'],
                ].map(([stage, source, target, timing], idx) => (
                  <tr key={stage} style={{ background: idx % 2 === 0 ? '#fff' : '#faf0ff' }}>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600, color: '#722ed1' }}>{stage}</td>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{source}</td>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{target}</td>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>{timing}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Route Decision Matrix */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-route" style={{ marginRight: 8 }} />Route Decision Matrix
          </h4>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: '#f6ffed' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>RouteType</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Condition</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Workflow</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>lockedStepScript</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['AIRoute', 'No locked steps (first run / all unlocked)', 'GenerateAndRunTestCase_MCPTool', 'All null → all MCPTool'],
                  ['AIWithLockedRoute', 'Some steps locked, some not', 'GenerateAndRunTestCase_MCPTool', 'Locked→script, Unlocked→null→MCPTool'],
                  ['LockRoute', 'All steps locked (IsLockQuery=true)', 'RunLockedTestCase', 'All populated (but LockRoute uses dedicated workflow)'],
                ].map(([route, cond, wf, lss], idx) => (
                  <tr key={route} style={{ background: idx % 2 === 0 ? '#fff' : '#f6ffed' }}>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600, color: '#52c41a' }}>{route}</td>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>{cond}</td>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{wf}</td>
                    <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>{lss}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ marginTop: 12, fontSize: 11, color: '#666', padding: '8px 12px', background: '#fff', borderRadius: 4 }}>
            <strong>Key Insight:</strong> AIWithLockedRoute is the only route where lockedStepScript matters for LLM routing. LockRoute uses a dedicated workflow (RunLockedTestCase) that bypasses LLM routing's step-by-step decision entirely.
          </div>
        </div>
      </div>
    ),
  },
  {
    id: 'execution-scenarios',
    icon: 'fas fa-cogs',
    name: 'Execution Scenarios & Architecture',
    completed: 4,
    total: 5,
    overview: 'Unified architecture for 6 execution scenarios (Monitor Run, Standard Run, Run From Standard, Batch Run, Debug Run, WriteBack). Introduces RunHistoryFactory, StepClassificationHelper, and compensation pattern for transaction safety. The Dynamic Execution Plan serves as a decision tool — not just a viewer — enabling pre-execution validation, in-execution monitoring, and post-execution diagnosis.',
    capabilities: [
      'RunHistoryFactory for consistent RunHistory creation',
      'StepClassificationHelper for auxiliary step detection',
      'Compensation pattern for multi-step operations (create → track → rollback on failure)',
      'Unified EnqueueTestCaseAsync entry point',
      'RunStatus lifecycle with Cancelled state',
      'Batch run queue with BaseCreateTime reset',
      'Dynamic Execution Plan: ECharts dependency graph with SVG arrow lines and click-to-highlight',
      'Bidirectional dependency display (upstream ← depends on + downstream → feeds into)',
      'Variable Map with Source enum mapping (From Case / User Input) and State separation',
      'Trace dual view mode: Overview (user-friendly) vs Debug (developer-oriented)',
      'Module context icons mapping trace phases to backend modules',
    ],
    architecture: 'RunHistoryFactory → StepClassification → LockVariableReplacement → EnqueueTestCase → PostExec Pipeline\n\nDynamic Execution Plan: ExecutionOrder (topological sort) → VariableMap (In/Out contracts) → DependencyGraph (ECharts DAG) → TracePanel (Overview/Debug)',
    specs: [],
    extraContent: null,
  },
  {
    id: 'nl-step-template',
    icon: 'fas fa-file-alt',
    name: 'WriteBack & Step Solidification',
    completed: 6,
    total: 6,
    overview: 'WriteBack allows users to solidify execution results back to the test case definition. The core workflow is: Approve (user confirms all steps passed) → Solidify (copy TestStepComplete and TestCaseDetail from RunHistory to TestCase) → Sync (TestCase fields match RunHistory). Before WriteBack, the original steps are auto-archived to CaseArchive for traceability. The IsWriteBackCompleted flag prevents accidental re-execution via Run From Start.',
    capabilities: [
      'WriteBack button: enabled only when all steps pass (TestCaseRunResult.Success)',
      'Auto-archive before WriteBack: saves original TestCaseDetail to CaseArchive (reuses existing archive logic)',
      'IsWriteBackCompleted state: set to true after WriteBack, cleared on step edit or Undo action',
      'Undo WriteBack Completed: explicit button to clear the flag and re-enable Run From Start',
      'Run From Start disabled when IsWriteBackCompleted = true',
      'Original steps traceability: view pre-WriteBack steps from CaseArchive via View Original Steps',
      'WriteBack via RunGuid: uses RunGuid instead of RunHistoryId for flexible execution identification',
      'NL template protection: ShouldPreserveTemplate detects builtin variable count loss and rejects overwrites',
      'WriteBackProcessor reverse replacement: converts runtime values back to template placeholders',
      'BuiltinVariableManager for detecting {Random}, {datetime}, {timestamp}',
    ],
    architecture: 'WriteBack Flow: User clicks WriteBack → Validate all steps passed → Auto-archive original to CaseArchive → Copy RunHistory.TestStepComplete/TestCaseDetail to TestCase → Set IsWriteBackCompleted = true → Commit transaction\n\nData Flow: Original → Executed → WriteBack → Archived\n\nState Machine: [New] → [Executed] → [WriteBack Completed] → [Undo] → [Executed] → ... → [Edit Steps] → [New]',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* Data Flow Diagram */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-exchange-alt" style={{ marginRight: 8 }} />WriteBack Data Flow
          </h4>
          <div style={{ fontSize: 12, fontFamily: 'monospace', lineHeight: 2, color: '#333' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span style={{ padding: '4px 12px', background: '#e6f7ff', borderRadius: 4, border: '1px solid #91d5ff' }}>📝 Original (TestCaseDetail)</span>
              <span style={{ color: '#999' }}>→ execute →</span>
              <span style={{ padding: '4px 12px', background: '#fff7e6', borderRadius: 4, border: '1px solid #ffd591' }}>⚡ Executed (RunHistory)</span>
              <span style={{ color: '#999' }}>→ WriteBack →</span>
              <span style={{ padding: '4px 12px', background: '#f6ffed', borderRadius: 4, border: '1px solid #b7eb8f' }}>✅ Synced (TestCase = RunHistory)</span>
              <span style={{ color: '#999' }}>→ archive →</span>
              <span style={{ padding: '4px 12px', background: '#f9f0ff', borderRadius: 4, border: '1px solid #d3adf7' }}>📦 Archived (CaseArchive)</span>
            </div>
          </div>
          <div style={{ marginTop: 12, fontSize: 11, color: '#666' }}>
            <strong>Key Principle:</strong> WriteBack is the only legitimate write path to TestCase.TestStepComplete and TestCaseDetail after execution (Iron Rule 2 exception). RunHistory data is never modified.
          </div>
        </div>

        {/* Button State Matrix */}
        <div style={{ padding: 16, background: '#fff0f6', borderRadius: 8, border: '1px solid #ffadd2', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#eb2f96' }}>
            <i className="fas fa-th" style={{ marginRight: 8 }} />Button State Matrix
          </h4>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse', minWidth: 600 }}>
              <thead>
                <tr style={{ background: '#fff0f6' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '2px solid #ffadd2' }}>State</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '2px solid #ffadd2' }}>WriteBack</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '2px solid #ffadd2' }}>Undo WB</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '2px solid #ffadd2' }}>Run From Start</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '2px solid #ffadd2' }}>Run Standard</th>
                  <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '2px solid #ffadd2' }}>View Original</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['Executing', 'Disabled', 'Hidden', 'Disabled', 'Disabled', 'Enabled'],
                  ['Has Failed Steps', 'Disabled', 'Hidden', 'Enabled', 'Enabled', 'Enabled'],
                  ['All Passed', 'Enabled', 'Hidden', 'Enabled', 'Enabled', 'Enabled'],
                  ['WriteBack Completed', 'Hidden', 'Enabled', 'Disabled', 'Enabled', 'Enabled'],
                  ['After Undo', 'Enabled', 'Hidden', 'Enabled', 'Enabled', 'Enabled'],
                ].map(([state, wb, undo, rfs, rs, vo], idx) => (
                  <tr key={state} style={{ background: idx % 2 === 0 ? '#fff' : '#fff0f6' }}>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>{state}</td>
                    {[wb, undo, rfs, rs, vo].map((val, i) => (
                      <td key={i} style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center' }}>
                        <span style={{
                          color: val === 'Enabled' ? '#52c41a' : val === 'Disabled' ? '#f5222d' : '#999',
                          fontWeight: val === 'Enabled' ? 600 : 400,
                        }}>{val}</span>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* API Reference */}
        <div style={{ padding: 16, background: '#e6f7ff', borderRadius: 8, border: '1px solid #91d5ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-plug" style={{ marginRight: 8 }} />API Endpoints
          </h4>
          <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#e6f7ff' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #91d5ff' }}>Method</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #91d5ff' }}>Endpoint</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #91d5ff' }}>Parameters</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #91d5ff' }}>Description</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['POST', '/api/TestCase/WriteBack', 'testCaseId, runGuid', 'Execute WriteBack: copy steps from RunHistory to TestCase'],
                ['POST', '/api/TestCase/UndoWriteBackCompleted', 'testCaseId', 'Clear IsWriteBackCompleted flag'],
                ['GET', '/api/TestCase/GetWriteBackStatus', 'testCaseId', 'Get WriteBack status (isWriteBackCompleted, hasArchive)'],
                ['GET', '/api/CaseArchive/GetCaseDetailByTestCaseId', 'testCaseId', 'Get original steps before WriteBack (reused)'],
              ].map(([method, endpoint, params, desc], idx) => (
                <tr key={endpoint} style={{ background: idx % 2 === 0 ? '#fff' : '#f0f7ff' }}>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ padding: '2px 6px', borderRadius: 3, background: method === 'POST' ? '#e6f7ff' : '#f6ffed', color: method === 'POST' ? '#1890ff' : '#52c41a', fontWeight: 600, fontSize: 10 }}>{method}</span></td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{endpoint}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{params}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>{desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Category 7: WriteBack Flow Simulation */}
        <div style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8, padding: '8px 12px', background: '#f6ffed', borderRadius: 6 }}>
            <i className="fas fa-check-circle" style={{ color: '#52c41a' }} />
            <span style={{ fontWeight: 600, fontSize: 13, color: '#52c41a' }}>Category 7: WriteBack Flow</span>
            <span style={{ fontSize: 11, color: '#999', marginLeft: 'auto' }}>25 cases · 23 PASS · 2 NOTE</span>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse', minWidth: 700 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0', width: 40 }}>#</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Scenario</th>
                  <th style={{ padding: '4px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0', width: 60 }}>Result</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['WB-001', 'WriteBack button enabled when all steps pass (TestCaseRunResult.Success)'],
                  ['WB-002', 'WriteBack button disabled when any step fails'],
                  ['WB-003', 'WriteBack button disabled during execution (RunStatus = Running)'],
                  ['WB-004', 'WriteBack copies RunHistory.TestStepComplete to TestCase.TestStepComplete'],
                  ['WB-005', 'WriteBack copies RunHistory.TestCaseDetail to TestCase.TestCaseDetail'],
                  ['WB-006', 'WriteBack sets IsWriteBackCompleted = true on success'],
                  ['WB-007', 'WriteBack auto-archives original TestCaseDetail to CaseArchive before overwriting'],
                  ['WB-008', 'WriteBack reuses existing CaseArchive if CaseArchiveId > 0'],
                  ['WB-009', 'WriteBack via RunGuid: uses GetRunHistoryByRunGuidAsync for flexible identification'],
                  ['WB-010', 'WriteBack validates RunHistory belongs to the TestCase (TestCaseId match)'],
                  ['WB-011', 'WriteBack transaction: archive + update are atomic (BeginTrans/CommitTrans)'],
                  ['WB-012', 'WriteBack transaction: rollback on archive failure'],
                  ['WB-013', 'WriteBack transaction: rollback on TestCase update failure'],
                  ['WB-014', 'RunHistory data unchanged after WriteBack'],
                  ['WB-015', 'TestCaseVariableEntity unchanged after WriteBack (variable contracts preserved)'],
                  ['WB-016', 'Run From Start disabled when IsWriteBackCompleted = true'],
                  ['WB-017', 'Undo WriteBack Completed clears IsWriteBackCompleted flag'],
                  ['WB-018', 'Undo WriteBack Completed re-enables Run From Start button'],
                  ['WB-019', 'Edit steps clears IsWriteBackCompleted flag automatically'],
                  ['WB-020', 'View Original Steps shows pre-WriteBack TestCaseDetail from CaseArchive'],
                  ['WB-021', 'WriteBack Completed status badge displayed in Run Result area'],
                  ['WB-022', 'WriteBack status persisted across page refresh (DB-backed IsWriteBackCompleted)'],
                  ['WB-023', 'WriteBackProcessor reverse replacement: converts runtime values back to template placeholders'],
                  ['WB-024', 'NOTE: WriteBack is the only legitimate write path to TestStepComplete after execution (Iron Rule 2 exception)'],
                  ['WB-025', 'NOTE: Batch WriteBack (Suite level) is not in current scope — tracked for future'],
                ].map(([id, desc], idx) => (
                  <tr key={id} style={{ background: idx % 2 === 0 ? '#fff' : '#fafafa' }}>
                    <td style={{ padding: '3px 8px', borderBottom: '1px solid #f5f5f5', fontFamily: 'monospace', fontSize: 10 }}>{id}</td>
                    <td style={{ padding: '3px 8px', borderBottom: '1px solid #f5f5f5' }}>{desc}</td>
                    <td style={{ padding: '3px 8px', borderBottom: '1px solid #f5f5f5', textAlign: 'center' }}><span style={{ color: id.startsWith('WB-024') || id.startsWith('WB-025') ? '#faad14' : '#52c41a', fontWeight: 600 }}>{id.startsWith('WB-024') || id.startsWith('WB-025') ? 'NOTE' : 'PASS'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Legend */}
        <div style={{ padding: '12px 16px', background: '#fafafa', borderRadius: 8, border: '1px solid #f0f0f0', display: 'flex', gap: 24, flexWrap: 'wrap', fontSize: 12 }}>
          <span><span style={{ color: '#52c41a', fontWeight: 600 }}>PASS</span> — Simulation passed, expected behavior confirmed</span>
          <span><span style={{ color: '#faad14', fontWeight: 600 }}>NOTE</span> — Known limitation, not a failure, tracked for future improvement</span>
        </div>
      </div>
    ),
  },
  {
    id: 'execution-trace',
    icon: 'fas fa-search',
    name: 'Execution Trace & Debug Info',
    completed: 3,
    total: 3,
    overview: 'Full observability into test execution with ExecutionTrace, FailureContext propagation to AI (LLM), and multi-point DebugInfo writing. Ensures every execution is traceable and debuggable.',
    capabilities: [
      'ExecutionTraceEntity for step-level tracing',
      'FailureContext with PreviousFailedSteps for AI context enrichment',
      'DebugInfo multi-point writing (pre-exec, post-exec, failure)',
      'SanitizeText JSON protection (skip JSON strings from sanitization)',
      'LLM Start Node variable declaration',
      'Suite-scoped VariablePool keys',
    ],
    specs: [],
  },
  {
    id: 'security-auth',
    icon: 'fas fa-shield-alt',
    name: 'Security & Authentication',
    completed: 2,
    total: 2,
    overview: 'JWT-based authentication with Bearer token, null-safe AuthorizeFilter, and CORS configuration. Ensures all API requests are authenticated and authorized.',
    capabilities: [
      'axiosInstance interceptor for automatic Authorization header',
      'AuthorizeFilter null-safe validation (handles empty ActionArguments)',
      'CORS configuration for cross-origin requests',
      'Cookie-based token storage with localStorage fallback',
    ],
    specs: [],
  },
  {
    id: 'cicd-cli',
    icon: 'fas fa-terminal',
    name: 'CI/CD & CLI Integration',
    completed: 0,
    total: 2,
    overview: 'CLI tool `mcp-test` for CI/CD integration with Service Account authentication, JUnit XML reports, Webhook callbacks, and multi-platform CI/CD support. Transforms Testing Coworker from a QA web tool into quality infrastructure.',
    capabilities: [
      'Service Account with mcp_sk_ API key (SHA256 hashed, project-scoped)',
      '11 CLI commands (auth, projects, suites, environments, modules, run, status, results, cancel, report, version)',
      '4 CI/CD platform integrations (GitHub Actions, Jenkins, GitLab CI, Azure DevOps)',
      'JUnit XML report generation for CI native understanding',
      'Webhook callback with HMAC-SHA256 signature',
      'Exit codes (0-6, 130) for CI/CD pipeline control',
    ],
    architecture: 'CI/CD Pipeline → mcp-test CLI → CliController → CliRunBLL → TestCaseEnqueueService → AI Agent',
    specs: [],
    extraContent: (
      <div className={styles['cli-link-card']}>
        <i className="fas fa-arrow-right" style={{ marginRight: 8 }} />
        <span>Explore the full CLI showcase →</span>
      </div>
    ),
  },
  {
    id: 'job-system-reliability',
    icon: 'fas fa-heartbeat',
    name: 'Job System & Reliability',
    completed: 1,
    total: 1,
    overview: 'Ensures test execution never gets permanently stuck by applying the Eventual Consistency principle: every state transition is atomic, and the system naturally converges to a consistent state through queue-driven retries. Zero false positives — only liveness-based detection, no time-based heuristics.',
    capabilities: [
      'Status-First Pipeline: commit RunResult before post-exec extras (atomic state transition)',
      'IsRunning Deadlock Auto-Recovery: detect and reset stuck Quartz jobs (>10min)',
      'ResultOrphan Detection: fix illegal Finished+NotRun(0) state automatically',
      'Startup Consistency Check: recover proven orphans on server restart (Running without CurrentRunningEntity)',
      'Liveness-based detection only: step timeout (10min no progress) and zombie (5min zero results)',
      'All recovery actions logged to DebugInfo with traceable categories',
      'Removed time-based detection (Stuck-Running 15min, NoStart 10min) to eliminate false positives',
      'Per-Step Heartbeat (LastStepTime): written synchronously before each step, consumed by Ghost/Zombie cleaners',
      'Centralized heartbeat guard: epoch-0 overwrite and post-terminal late heartbeats rejected in one service-layer choke point',
      'P-Fix-LockForward (2026-09): heartbeat detects stuck cases, NOT concurrency overshoot — concurrency is enforced by decision-point run-lock reservation',
    ],
    architecture: 'Queue (Quartz) → Consumer (Atomic Commit) → Post-Exec (Best-Effort)\n\nAuto-Recovery: IsRunning Deadlock → ResultOrphan → Startup Check → DebugInfo',
    specs: [],
    extraContent: (
      <>
      <div style={{ marginTop: 16, padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f' }}>
        <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
          <i className="fas fa-users" style={{ marginRight: 8 }} />User Research — Job System Reliability Value (30 Users)
        </h4>
        <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: '#f0fff0' }}>
              <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Role</th>
              <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f', width: 50 }}>Count</th>
              <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Pain Point</th>
              <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Value from Auto-Recovery</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>QA Engineer</td>
              <td style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0' }}>10</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>"Results stuck at Pending, have to manually refresh"</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>Zero manual intervention — results always converge to correct state</td>
            </tr>
            <tr>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>Developer</td>
              <td style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0' }}>8</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>"Which recovery action fixed my case? Need audit trail"</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>Every recovery logged to DebugInfo with category and evidence</td>
            </tr>
            <tr>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>Test Lead</td>
              <td style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0' }}>5</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>"False positives — legitimate runs marked as Failed"</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>Liveness-based detection only — zero false positives guaranteed</td>
            </tr>
            <tr>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>DevOps</td>
              <td style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0' }}>4</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>"Server restart leaves cases in limbo"</td>
              <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>Startup Consistency Check auto-recovers proven orphans</td>
            </tr>
            <tr>
              <td style={{ padding: '6px 8px' }}>Product Manager</td>
              <td style={{ padding: '6px 8px', textAlign: 'center' }}>3</td>
              <td style={{ padding: '6px 8px' }}>"Can we trust the test results? Are they accurate?"</td>
              <td style={{ padding: '6px 8px' }}>Eventual consistency guarantees results are always correct</td>
            </tr>
          </tbody>
        </table>
        <div style={{ marginTop: 12, fontSize: 12, color: '#666' }}>
          <strong>Core Principle:</strong> Eventual Consistency — every state transition is atomic, the system naturally converges to a consistent state through queue-driven retries. No manual intervention needed.
        </div>
        <div style={{ marginTop: 8, fontSize: 11, color: '#999' }}>
          <strong>Design Decision:</strong> Removed time-based detection (Stuck-Running 15min, NoStart 10min) because they caused false positives. Liveness-based detection (step timeout, zombie detection) provides the same safety net with zero false positive risk.
        </div>
      </div>
      {/* ── Per-Step Heartbeat Mechanism (LastStepTime) ── */}
      <div style={{ marginTop: 16, padding: 20, background: '#0a1a2f', borderRadius: 12, color: 'white' }}>
        <h4 style={{ margin: '0 0 6px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
          <i className="fas fa-heartbeat" style={{ marginRight: 4 }} />Per-Step Heartbeat Mechanism (LastStepTime)
        </h4>
        <div style={{ fontSize: 11, color: '#a0b8cc', marginBottom: 14, lineHeight: 1.6 }}>
          A per-step liveness signal written to RunHistory.LastStepTime. Its single responsibility is to let the
          Ghost/Zombie cleaners distinguish <strong style={{ color: '#69c0ff' }}>truly stuck</strong> cases from
          <strong style={{ color: '#95de64' }}> slow-but-active</strong> cases. Verified in production 2026-09-01.
        </div>
        {/* Writers */}
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
          <div style={{ flex: 1, minWidth: 240, background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
              <i className="fas fa-pen" style={{ marginRight: 6 }} />Writer #1 — OrchestratorStepExecutor (primary)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              Updates <code style={{ color: '#ffd666' }}>LastStepTime = stepStart</code> synchronously BEFORE each step.
              Intentionally NOT fire-and-forget: a missed heartbeat is worse than a slow DB write — a missed beat is the
              exact root cause this mechanism eliminates. Failure is non-fatal (warn + proceed).
            </div>
          </div>
          <div style={{ flex: 1, minWidth: 240, background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
              <i className="fas fa-pen" style={{ marginRight: 6 }} />Writer #2 — UpdateTestCaseRunResultToBatchDetailJob
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              Derives heartbeats from the latest RunResult. All writers go through the same guarded
              <code style={{ color: '#ffd666' }}> UpdateLastStepTimeAsync</code>.
            </div>
          </div>
        </div>
        {/* Guard */}
        <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16, marginBottom: 10 }}>▼</div>
        <div style={{ background: 'rgba(250,173,20,0.12)', border: '1px solid rgba(250,173,20,0.35)', borderRadius: 10, padding: '12px 16px', marginBottom: 10 }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: '#ffc53d', marginBottom: 6 }}>
            <i className="fas fa-shield" style={{ marginRight: 6 }} />Centralized Guard — ProtectHeartbeatBeforeUpdateAsync (service layer)
          </div>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
            Single choke point that replaced 9+ scattered patches. Rejects: (1) epoch-0 (0001-01-01) overwrites from EF
            UpdateAllField stale-entity copies; (2) late heartbeats arriving AFTER the case reached a terminal state
            (Finished/Cancelled). Read-only display APIs can no longer mutate LastStepTime.
          </div>
        </div>
        {/* Consumers */}
        <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16, marginBottom: 10 }}>▼</div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
          <div style={{ flex: 1, minWidth: 240, background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '12px 16px' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 6 }}>
              <i className="fas fa-ghost" style={{ marginRight: 6 }} />Consumer #1 — CleanGhostRunningAsync (AutoJob)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              Only inspects rows with NO CurrentRunning record. Classification:
              LastStepTime &gt; now-10min → active, skip; LastStepTime &lt; now-10min → truly stuck → mark
              Finished+Blocked + cascade-block downstream. Null (legacy) → fall back to StartRunTime 5-min guard.
              60s grace period protects the enqueue→launch window. Fresh-row re-verify before every write (P-Fix-ZombieRace).
            </div>
          </div>
          <div style={{ flex: 1, minWidth: 240, background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '12px 16px' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 6 }}>
              <i className="fas fa-skull" style={{ marginRight: 6 }} />Consumer #2 — CleanupZombieCasesAsync (AutoJob)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              Type A: started but exceeded 600s overall timeout. Type B: enqueued 120s+ but never launched
              (StartRunTime=null orphans that GetNeedToRunTestCase will never re-pick). Marks Failure+Finished,
              deletes CurrentRunning, releases the cancellation token.
            </div>
          </div>
        </div>
        {/* Scope boundary */}
        <div style={{ background: 'rgba(255,77,79,0.10)', border: '1px solid rgba(255,77,79,0.35)', borderRadius: 10, padding: '12px 16px' }}>
          <div style={{ fontSize: 12, fontWeight: 600, color: '#ff7875', marginBottom: 6 }}>
            <i className="fas fa-exclamation-triangle" style={{ marginRight: 6 }} />Scope Boundary — Why Heartbeat Did NOT Catch the Concurrency Overshoot (maxConcurrent=3, measured 6)
          </div>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7 }}>
            The heartbeat is a <strong style={{ color: '#ffc53d' }}>liveness/stuck detector, not a concurrency limiter</strong>.
            (1) All 6 overshoot cases were alive: CurrentRunning records existed, StartRunTime set, LastStepTime fresh —
            every watchdog judged them &quot;healthy, skip&quot;. (2) The guards are deliberately conservative (60s grace,
            5min/10min thresholds, fresh-row re-verify) to guarantee zero false positives — &quot;alive but too many&quot;
            matches no rule. (3) DB-vs-memory inconsistency detection also fails: memory lock count includes the
            overshoot too, so both sides agree. (4) The TOCTOU window (decision sees a slot; lock acquired seconds later)
            is structurally invisible to any DB/heartbeat-based watchdog. The correct fix — implemented and verified
            2026-09-01 as <strong style={{ color: '#69c0ff' }}>P-Fix-LockForward</strong> — is run-lock reservation AT the
            dispatch decision point (DirectRun + AutoJob), making the count decision-accurate for every dispatcher
            (measured: 8/8 cases, peak 3/3, zero overshoot, zero leak).
          </div>
        </div>
      </div>
      </>
    ),
  },
  {
    id: 'simulation-test-suite',
    icon: 'fas fa-vial',
    name: 'Simulation Test Suite',
    completed: 300,
    total: 300,
    overview: '300 end-to-end simulation test cases covering the Two-Phase Variable Preprocessing architecture. Cases are organized into 6 categories: Cross-Case Variable Propagation, ResolvedValue Consistency, Idempotency, Run Integration, Lock Integration, and Frontend Integration. All cases passed simulation with TwoPhaseVariableConfig.Enabled=true.',
    capabilities: [
      'Cross-Case Out/In variable propagation with sharedMap',
      'ResolvedValue consistency across single execution scope (RunGuid match)',
      'Idempotent ResolvedValue generation on repeated Case execution',
      '3 Run entry points (Controller, CLI, AIAgent) with TwoPhase switch control',
      'Lock mode variable replacement with In-variable filtering',
      'Frontend Drawer-based VariablePanel with TwoPhase read-only display',
      'BatchRun status banner with Run button联动禁用 (C134)',
      'Case failure ResolvedValue invalidation (P32/P6)',
    ],
    architecture: 'PreprocessAsync (DAG sort → sharedMap) → BatchUpdateResolvedValue → Execution (RunGuid match) → PostExec (InvalidateOnFailure)',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 8px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-chart-bar" style={{ marginRight: 8 }} />Simulation Summary
          </h4>
          <div style={{ display: 'flex', gap: 24, flexWrap: 'wrap' }}>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: 32, fontWeight: 700, color: '#52c41a' }}>294</div>
              <div style={{ fontSize: 12, color: '#666' }}>PASS</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: 32, fontWeight: 700, color: '#faad14' }}>6</div>
              <div style={{ fontSize: 12, color: '#666' }}>NOTE</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: 32, fontWeight: 700, color: '#f5222d' }}>0</div>
              <div style={{ fontSize: 12, color: '#666' }}>FAIL</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: 32, fontWeight: 700, color: '#1890ff' }}>300</div>
              <div style={{ fontSize: 12, color: '#666' }}>TOTAL</div>
            </div>
          </div>
        </div>
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-layer-group" style={{ marginRight: 8 }} />Category Breakdown
          </h4>
          <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#f6ffed' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Category</th>
                <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>Cases</th>
                <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>PASS</th>
                <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>NOTE</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Focus</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['Cat 1: Cross-Case Variable Propagation', '80', '80', '0', 'Out/In variable propagation, fan-out, chained, diamond, Suite isolation'],
                ['Cat 2: ResolvedValue Consistency', '60', '60', '0', 'RunGuid match, DB persistence, failure invalidation, Lock mode filtering'],
                ['Cat 3: Idempotency', '40', '40', '0', 'Re-run consistency, BatchRun independence, builtin variable non-idempotency'],
                ['Cat 4: Run Integration', '50', '48', '2', '3 entry points (Controller/CLI/AIAgent), ScreenName, BatchRun banner'],
                ['Cat 5: Lock Integration', '40', '38', '2', 'Lock variable replacement, In-only filter, GenPhase template preservation'],
                ['Cat 6: Frontend Integration', '30', '28', '2', 'VariablePanel, BatchRun status, ScreenName display, real-time refresh'],
              ].map(([cat, total, pass, note, focus], idx) => (
                <tr key={cat} style={{ background: idx % 2 === 0 ? '#fff' : '#f6ffed' }}>
                  <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>{cat}</td>
                  <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center' }}>{total}</td>
                  <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#52c41a', fontWeight: 600 }}>{pass}</td>
                  <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#faad14', fontWeight: 600 }}>{note}</td>
                  <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 11, color: '#666' }}>{focus}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    ),
  },
  {
    id: 'orchestrator',
    icon: 'fas fa-robot',
    name: 'Orchestrator Engine',
    completed: 8,
    total: 8,
    overview: 'The Orchestrator Engine replaces the LLM workflow with a local C# orchestration pipeline that directly calls MCP Tools + OpenAI. It implements a four-phase execution model (Standardize → Login → Step Execution → Cleanup) with three routing strategies (LockRoute, AIRoute, AIWithLockedRoute). MCP tool calls are prioritized for deterministic code generation (<1s), with LLM fallback for unsupported operations (5-15s). All error messages and traces use English for international consistency.',
    capabilities: [
      'Four-phase execution pipeline: Standardize → Login → Step Execution → Cleanup',
      'Three routing strategies: LockRoute (skip AI), AIRoute (AI-first), AIWithLockedRoute (locked+AI fallback)',
      'Dual MCP Server architecture: playwright_mcp (infra) + oneforma_mcp (business)',
      'MCP tool priority: oneforma_mcp deterministic code generation (<1s) over LLM (5-15s)',
      'Locked script three-tier fallback: MCP re-route → LLM generation → step failed (self-healing)',
      'Lock table self-update on fallback success: prevents infinite fallback loops',
      'Two-layer pipeline prefetch: Layer 1 (Tool Router, no HTML) + Layer 2 (LLM script, read-only only)',
      'Two-phase variable architecture: GenPhase (placeholders) + ExecPhase (runtime replacement)',
      'Execution source tracking: locked / mcp / llm / locked_fallback_mcp / locked_fallback_llm',
      'Retry with exponential backoff: LLM 3 retries, MCP 3 retries, 1s base delay',
      'DebugInfo correlation: runGuid-based trace across all phases and steps',
      'Graceful degradation: MCP failure → LLM fallback, locked failure → MCP/LLM fallback, Orchestrator failure → LLM workflow fallback',
      'Embedded prompt resources: 3 prompt files loaded via OrchestratorPromptProvider',
      'Performance: locked script ~3s/step vs AI ~8s/step; Run Standard 2.5x faster than Run From Start',
    ],
    architecture: 'OrchestratorEngine → CaseExecutionOrchestrator → (OrchestratorPhaseExecutor + OrchestratorStepExecutor + OrchestratorToolRouter) → OrchestratorMcpService (MCP/REST) + OrchestratorOpenAiService (LLM) → OrchestratorResultService (DB write)',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* ── Full Architecture Diagram ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-project-diagram" style={{ marginRight: 4 }} />Orchestrator Full-Scenario Architecture
          </h4>

          {/* Entry Point */}
          <div style={{ background: 'rgba(114,46,209,0.2)', border: '1px solid rgba(114,46,209,0.5)', borderRadius: 10, padding: '12px 16px', marginBottom: 8 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#b37feb', marginBottom: 4 }}>
              <i className="fas fa-sign-in-alt" style={{ marginRight: 6 }} />Entry: ExecuteViaOrchestrator
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              Controller → OrchestratorEngine.ExecuteAsync → reads AIWorkFlowEntity (BaseUrl, ApiKey from DB) + appsettings.json (MCP endpoints, OpenAI config)
            </div>
          </div>
          <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

          {/* Engine Core */}
          <div style={{ background: 'rgba(24,144,255,0.15)', border: '1px solid rgba(24,144,255,0.4)', borderRadius: 10, padding: '12px 16px', marginBottom: 8 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
              <i className="fas fa-cogs" style={{ marginRight: 6 }} />OrchestratorEngine (OrchestratorEngine.cs)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              Reads previous failure info → Creates McpService + OpenAiService → Delegates to CaseExecutionOrchestrator → On exception: WriteFailedEndAndCleanup + fallback to LLM workflow
            </div>
          </div>
          <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

          {/* Four Phases */}
          <div style={{ background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '14px 16px', marginBottom: 8 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 10 }}>
              <i className="fas fa-layer-group" style={{ marginRight: 6 }} />CaseExecutionOrchestrator — Four-Phase Pipeline (CaseExecutionOrchestrator.cs)
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {[
                { phase: 'Phase 1', name: 'Standardize', color: '#69c0ff', desc: 'OrchestratorPhaseExecutor.StandardizeStepsAsync → OpenAI (01-StandardizeTestSteps-System.txt) → structured JSON steps. LockRoute skips this phase.' },
                { phase: 'Phase 2', name: 'Login', color: '#ffc53d', desc: 'OrchestratorPhaseExecutor.ExecuteLoginAsync → McpService.LoginAsync (playwright_mcp login) → variable replacement on login config' },
                { phase: 'Phase 3', name: 'Step Execution', color: '#95de64', desc: 'OrchestratorStepExecutor.ExecuteStepAsync → per-step routing via OrchestratorToolRouter → MCP tool OR LLM script gen → McpService.ExecuteScriptAsync' },
                { phase: 'Phase 4', name: 'Cleanup', color: '#ff85c0', desc: 'OrchestratorPhaseExecutor.ExecuteCloseBrowserAsync → McpService.CloseBrowserAsync → OrchestratorResultService.FinalizeRunStatus' },
              ].map((p) => (
                <div key={p.phase} style={{ flex: 1, minWidth: 220, background: 'rgba(255,255,255,0.06)', borderRadius: 8, padding: '10px 12px', border: `1px solid ${p.color}33` }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: p.color, marginBottom: 4 }}>{p.phase}: {p.name}</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>{p.desc}</div>
                </div>
              ))}
            </div>
          </div>
          <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

          {/* Three Routing Strategies */}
          <div style={{ background: 'rgba(250,173,20,0.12)', border: '1px solid rgba(250,173,20,0.3)', borderRadius: 10, padding: '14px 16px', marginBottom: 8 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#ffc53d', marginBottom: 10 }}>
              <i className="fas fa-route" style={{ marginRight: 6 }} />Three Routing Strategies (OrchestratorToolRouter.cs)
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {[
                { name: 'LockRoute', color: '#52c41a', desc: 'Step is locked (TestScript exists). Skip AI standardization. Inject locked script directly. Fastest path — no LLM call needed.' },
                { name: 'AIRoute', color: '#1890ff', desc: 'Step not locked. Route via OrchestratorToolRouter: 1) Match rule → oneforma_mcp tool call (deterministic code, <1s). 2) No match → LLM Agent route (03-McpToolRouter-Agent-System.txt). 3) Fallback → LLM script generation (02-GeneratePlaywrightScript-System.txt).' },
                { name: 'AIWithLockedRoute', color: '#fa8c16', desc: 'Step has locked script but also needs AI. Try locked script first. If execution fails, fall back to AIRoute for AI-generated script.' },
              ].map((r) => (
                <div key={r.name} style={{ flex: 1, minWidth: 200, background: 'rgba(255,255,255,0.06)', borderRadius: 8, padding: '10px 12px', border: `1px solid ${r.color}33` }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: r.color, marginBottom: 4 }}>{r.name}</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>{r.desc}</div>
                </div>
              ))}
            </div>
          </div>
          <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

          {/* Infrastructure Layer */}
          <div style={{ background: 'rgba(235,47,150,0.12)', border: '1px solid rgba(235,47,150,0.3)', borderRadius: 10, padding: '14px 16px', marginBottom: 8 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#ff85c0', marginBottom: 10 }}>
              <i className="fas fa-server" style={{ marginRight: 6 }} />Infrastructure Layer
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <div style={{ flex: 1, minWidth: 200, background: 'rgba(255,255,255,0.06)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(82,196,26,0.3)' }}>
                <div style={{ fontSize: 10, fontWeight: 600, color: '#95de64', marginBottom: 4 }}>OrchestratorMcpService (MCP/REST)</div>
                <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                  Dual MCP Server via McpProtocolClient (JSON-RPC 2.0 over HTTP):<br />
                  • playwright_mcp: /api/mcp — execute_script, close_browser, login, get_page_html, ping<br />
                  • oneforma_mcp: /oneforma/mcp — fill_input, select_option, click_button, navigate_menu, verify_*, upload_file<br />
                  REST fallback: /api/login, /api/execute_script, /api/close_browser, /api/get_page_html
                </div>
              </div>
              <div style={{ flex: 1, minWidth: 200, background: 'rgba(255,255,255,0.06)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(24,144,255,0.3)' }}>
                <div style={{ fontSize: 10, fontWeight: 600, color: '#69c0ff', marginBottom: 4 }}>OrchestratorOpenAiService (LLM)</div>
                <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                  OpenAI Chat Completions API:<br />
                  • Standardize steps: 01-StandardizeTestSteps-System.txt (temp=0.3, max_tokens=20480)<br />
                  • Generate script: 02-GeneratePlaywrightScript-System.txt (temp=0.1, max_tokens=16384)<br />
                  • Tool route agent: 03-McpToolRouter-Agent-System.txt (Function Calling)<br />
                  Retry: 3 attempts with exponential backoff (1s, 2s, 3s)
                </div>
              </div>
            </div>
          </div>
          <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

          {/* Result Layer */}
          <div style={{ background: 'rgba(114,46,209,0.15)', border: '1px solid rgba(114,46,209,0.4)', borderRadius: 10, padding: '12px 16px' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#b37feb', marginBottom: 4 }}>
              <i className="fas fa-database" style={{ marginRight: 6 }} />OrchestratorResultService (DB Write + DebugInfo)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.6 }}>
              WriteStepResultAsync → WriteRunDebugInfoAsync (runGuid correlation) → FinalizeRunStatus (Success/Partial/Failure) → WriteFailedEndAndCleanup (on exception, marks run as Failure, closes browser)
            </div>
          </div>
        </div>

        {/* ── Deployment Configuration ── */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-server" style={{ marginRight: 8 }} />Deployment Configuration (appsettings.json → Orchestrator section)
          </h4>
          <div style={{ fontSize: 12, lineHeight: 1.8, color: '#333' }}>
            <div style={{ marginBottom: 12, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #d9d9d9' }}>
              <div style={{ fontWeight: 600, color: '#1890ff', marginBottom: 6 }}>MCP Server Configuration</div>
              <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ background: '#e6f7ff' }}>
                    <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>Key</th>
                    <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>Example Value</th>
                    <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>Description</th>
                  </tr>
                </thead>
                <tbody>
                  <tr><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>Orchestrator:MCP:BaseUrl</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>http://localhost:8001</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Python MCP Server base URL (FastAPI host:port)</td></tr>
                  <tr><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>Orchestrator:MCP:PlaywrightMcpEndpoint</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>http://localhost:8001/api/mcp</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>playwright_mcp MCP protocol endpoint (Mount "/api" + "/mcp")</td></tr>
                  <tr><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>Orchestrator:MCP:OneFormaMcpEndpoint</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>http://localhost:8001/oneforma/mcp</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>oneforma_mcp MCP protocol endpoint (Mount "/oneforma" + "/mcp"). Optional — falls back to LLM if not configured.</td></tr>
                  <tr><td style={{ padding: '4px 8px', fontFamily: 'monospace' }}>Orchestrator:MCP:Protocol</td><td style={{ padding: '4px 8px', fontFamily: 'monospace' }}>rest | mcp</td><td style={{ padding: '4px 8px' }}>"rest" = FastAPI REST endpoints (limited). "mcp" = JSON-RPC 2.0 protocol (full tool access, recommended).</td></tr>
                </tbody>
              </table>
            </div>
            <div style={{ marginBottom: 12, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #d9d9d9' }}>
              <div style={{ fontWeight: 600, color: '#722ed1', marginBottom: 6 }}>OpenAI LLM Configuration</div>
              <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ background: '#f9f0ff' }}>
                    <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Key</th>
                    <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Example Value</th>
                    <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Description</th>
                  </tr>
                </thead>
                <tbody>
                  <tr><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>Orchestrator:OpenAI:BaseUrl</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>http://159.27.51.86:8090/v1</td><td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>OpenAI-compatible API base URL (without /chat/completions). Can be LLM proxy or direct OpenAI.</td></tr>
                  <tr><td style={{ padding: '4px 8px', fontFamily: 'monospace' }}>Orchestrator:OpenAI:Model</td><td style={{ padding: '4px 8px', fontFamily: 'monospace' }}>gpt-4o</td><td style={{ padding: '4px 8px' }}>LLM model name. Default fallback: gpt-4.1 (OrchestratorConstants.DEFAULT_LLM_MODEL)</td></tr>
                </tbody>
              </table>
              <div style={{ marginTop: 8, fontSize: 11, color: '#666', background: '#fffbe6', padding: '6px 10px', borderRadius: 4, border: '1px solid #ffe58f' }}>
                <strong>Note:</strong> ApiKey is NOT stored in appsettings.json. It is read from AIWorkFlowEntity table in DB (shared with LLM workflow credentials) for security.
              </div>
            </div>
            <div style={{ padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #d9d9d9' }}>
              <div style={{ fontWeight: 600, color: '#fa8c16', marginBottom: 6 }}>Python MCP Server Prerequisites</div>
              <div style={{ fontSize: 11, color: '#333', lineHeight: 1.8 }}>
                • Python 3.13+ required<br />
                • Start command: <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>python main.py</code> (listens on configured port, default 8001)<br />
                • Health check: <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>GET http://localhost:8001/api/ping</code><br />
                • Two MCP servers mounted: playwright_mcp at /api, oneforma_mcp at /oneforma<br />
                • Both use streamable_http transport with JSON-RPC 2.0 protocol
              </div>
            </div>
          </div>
        </div>

        {/* ── Prompt Files ── */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, border: '1px solid #ffd591', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#fa8c16' }}>
            <i className="fas fa-file-alt" style={{ marginRight: 8 }} />Prompt Files (Embedded Resources)
          </h4>
          <div style={{ fontSize: 12, color: '#333' }}>
            <div style={{ marginBottom: 8 }}>
              Prompts are stored as embedded .txt resources under <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>YiSha.Business/AIMCPPlaywright/Orchestrator/Prompts/</code> and loaded at runtime via <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>OrchestratorPromptProvider</code>.
            </div>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: '#fffbe6' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffe58f' }}>File</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffe58f' }}>Purpose</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffe58f' }}>Used By</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffe58f' }}>Parameters</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>01-StandardizeTestSteps-System.txt</td>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>System prompt for standardizing natural language test steps into structured JSON</td>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>OrchestratorPhaseExecutor.StandardizeStepsAsync (Phase 1)</td>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>temp=0.3, max_tokens=20480</td>
                </tr>
                <tr>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>02-GeneratePlaywrightScript-System.txt</td>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>System prompt for generating Playwright Python scripts from structured steps + HTML</td>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>OrchestratorOpenAiService.GenerateAndRunScriptAsync (Phase 3 LLM fallback)</td>
                  <td style={{ padding: '6px 8px', borderBottom: '1px solid #f0f0f0' }}>temp=0.1, max_tokens=16384</td>
                </tr>
                <tr>
                  <td style={{ padding: '6px 8px', fontFamily: 'monospace', fontSize: 10 }}>03-McpToolRouter-Agent-System.txt</td>
                  <td style={{ padding: '6px 8px' }}>System prompt for MCP tool routing agent (Function Calling to select appropriate oneforma_mcp tool)</td>
                  <td style={{ padding: '6px 8px' }}>OrchestratorToolRouter.LlmAgentRouteAsync (Phase 3 AIRoute)</td>
                  <td style={{ padding: '6px 8px' }}>Function Calling mode, returns tool_name + arguments</td>
                </tr>
              </tbody>
            </table>
            <div style={{ marginTop: 8, fontSize: 11, color: '#666' }}>
              Backward-compatible access: <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>OrchestratorPrompts.STANDARDIZE_SYSTEM</code> and <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM</code> delegate to OrchestratorPromptProvider.
            </div>
          </div>
        </div>

        {/* ── Error Handling & Stability ── */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-shield-alt" style={{ marginRight: 8 }} />Error Handling &amp; Stability Guarantees
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {[
              { level: 'Engine', desc: 'OrchestratorEngine wraps entire execution in try/catch. On any unhandled exception: WriteFailedEndAndCleanup (marks run as Failure, closes browser), then falls back to LLM workflow.' },
              { level: 'Phase', desc: 'Each phase (Standardize, Login, Step, Cleanup) has independent try/catch. Phase failure logs DebugInfo with runGuid correlation and continues to cleanup phase.' },
              { level: 'Step', desc: 'Per-step execution catches exceptions. Failed step is marked as "failed" but does NOT stop subsequent steps. All step results are collected regardless of individual failures.' },
              { level: 'MCP', desc: 'MCP calls retry 3 times with exponential backoff (1s, 2s, 3s). Session expiry triggers automatic reset + retry. MCP tool failure falls back to LLM script generation.' },
              { level: 'LLM', desc: 'OpenAI calls retry 3 times with exponential backoff. On final failure, throws InvalidOperationException with full trace — caught by step-level handler.' },
              { level: 'Result', desc: 'OrchestratorResultService wraps all DB writes in try/catch. DebugInfo save failure is logged but does NOT affect main result flow. FinalizeRunStatus failure is logged but does NOT throw.' },
              { level: 'Browser', desc: 'Browser close is always attempted in finally/cleanup phase. WriteFailedEndAndCleanup ensures browser is closed even on catastrophic failure.' },
            ].map((item) => (
              <div key={item.level} style={{ display: 'flex', gap: 10, padding: 8, background: '#fff', borderRadius: 6, border: '1px solid #ffa39e33' }}>
                <div style={{ minWidth: 70, fontWeight: 600, fontSize: 11, color: '#f5222d' }}>{item.level}</div>
                <div style={{ fontSize: 11, color: '#333', lineHeight: 1.5 }}>{item.desc}</div>
              </div>
            ))}
          </div>
        </div>

        {/* ── File Map ── */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-folder-open" style={{ marginRight: 8 }} />Source File Map
          </h4>
          <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#e6f7ff' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>File</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>Responsibility</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['OrchestratorEngine.cs', 'Entry point, DI assembly, failure info retrieval, LLM fallback'],
                ['CaseExecutionOrchestrator.cs', 'Four-phase pipeline orchestration, route decision, step result collection'],
                ['OrchestratorPhaseExecutor.cs', 'Phase-level operations: standardize, login, variable replacement, close browser'],
                ['OrchestratorStepExecutor.cs', 'Per-step execution: route dispatch, MCP/LLM call, result capture'],
                ['OrchestratorToolRouter.cs', 'Step routing: rule matching, oneforma_mcp tool call, LLM Agent route'],
                ['OrchestratorMcpService.cs', 'MCP/REST communication layer, dual server, retry logic'],
                ['McpProtocolClient.cs', 'JSON-RPC 2.0 client: initialize, tools/call, SSE parsing, session management'],
                ['OrchestratorOpenAiService.cs', 'OpenAI Chat Completions: standardize, script gen, raw call (Function Calling)'],
                ['OrchestratorResultService.cs', 'DB writes: step results, DebugInfo, run status finalization, cleanup'],
                ['OrchestratorConstants.cs', 'Constants: retry counts, temperatures, max tokens, timeouts, HTML truncate length'],
                ['OrchestratorPromptProvider.cs', 'Embedded resource loader for prompt .txt files'],
                ['OrchestratorPrompts.cs', 'Backward-compatible prompt constants (delegates to PromptProvider)'],
                ['OrchestratorScriptGenPrompt.cs', 'Backward-compatible script gen prompt constant (delegates to PromptProvider)'],
                ['Prompts/01-StandardizeTestSteps-System.txt', 'System prompt: standardize test steps to JSON'],
                ['Prompts/02-GeneratePlaywrightScript-System.txt', 'System prompt: generate Playwright Python script'],
                ['Prompts/03-McpToolRouter-Agent-System.txt', 'System prompt: MCP tool routing agent (Function Calling)'],
              ].map(([file, desc]) => (
                <tr key={file}>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{file}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>{desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* ── Locked Script Fallback & Self-Healing ── */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-heartbeat" style={{ marginRight: 8 }} />Locked Script Fallback &amp; Self-Healing
          </h4>
          <div style={{ fontSize: 12, color: '#333', marginBottom: 12, lineHeight: 1.6 }}>
            When a locked script fails (<code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>executionSource == "locked"</code> and <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>resultStatus != "success"</code>), the engine activates a <strong>three-tier fallback</strong> to guarantee execution resilience — ensuring "Run Standard" is never less stable than "Run From Start".
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {[
              {
                tier: 'Tier 1',
                title: 'MCP Tool Re-Route',
                color: '#1890ff',
                desc: 'Re-invoke OrchestratorToolRouter with real-time page context. Call oneforma_mcp tool → download fresh script → execute. Condition: OrchestratorToolRouter.CouldMatchTool(step.Action) returns true (no dependency on step.McpToolCallName).',
              },
              {
                tier: 'Tier 2',
                title: 'LLM Script Generation',
                color: '#722ed1',
                desc: 'McpGetPageHtml (current DOM snapshot) → OpenAI generates new Playwright script with failure context injected → execute. Used when MCP tool also failed or no tool matches.',
              },
              {
                tier: 'Tier 3',
                title: 'Step Failed',
                color: '#f5222d',
                desc: 'No more fallback. Remaining steps are marked "skipped". Phase 4 (close browser) still runs to clean up resources.',
              },
            ].map((item) => (
              <div key={item.tier} style={{ display: 'flex', gap: 10, padding: 10, background: '#fff', borderRadius: 6, border: `1px solid ${item.color}33` }}>
                <div style={{ minWidth: 56, fontWeight: 700, fontSize: 11, color: item.color, fontFamily: 'monospace' }}>{item.tier}</div>
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: 12, color: '#333', marginBottom: 3 }}>{item.title}</div>
                  <div style={{ fontSize: 11, color: '#666', lineHeight: 1.5 }}>{item.desc}</div>
                </div>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 12, padding: 12, background: '#f6ffed', borderRadius: 6, border: '1px solid #b7eb8f' }}>
            <div style={{ fontWeight: 600, fontSize: 12, color: '#52c41a', marginBottom: 6 }}>
              <i className="fas fa-sync-alt" style={{ marginRight: 6 }} />Lock Table Self-Update (Key Self-Healing Mechanism)
            </div>
            <div style={{ fontSize: 11, color: '#333', lineHeight: 1.6 }}>
              When a fallback succeeds, the engine <strong>immediately updates</strong> the Lock table record for that step:
            </div>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse', marginTop: 8 }}>
              <thead>
                <tr style={{ background: '#f6ffed' }}>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Lock Field</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Updated With</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['TestScript', 'Fallback script (decoded from Base64)'],
                  ['MCPToolCallName', 'Re-routed tool name (if MCP fallback)'],
                  ['MCPToolCallInput', 'Re-routed tool arguments (if MCP fallback)'],
                  ['UseMCPToolCall', '1 (if MCP fallback)'],
                ].map(([field, value]) => (
                  <tr key={field}>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10 }}>{field}</td>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 10 }}>{value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div style={{ marginTop: 8, fontSize: 11, color: '#666', background: '#fffbe6', padding: '6px 10px', borderRadius: 4, border: '1px solid #ffe58f' }}>
              <strong>Before:</strong> Locked script fails → fallback succeeds → Lock table unchanged → next run fails again → infinite fallback loop.<br />
              <strong>After:</strong> Locked script fails → fallback succeeds → Lock table updated → next run succeeds directly.
            </div>
          </div>
        </div>

        {/* ── Execution Source Tracking ── */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-tags" style={{ marginRight: 8 }} />Execution Source Tracking
          </h4>
          <div style={{ fontSize: 12, color: '#333', marginBottom: 8 }}>
            Every step execution is tagged with an <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>executionSource</code> field for full observability:
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: '#e6f7ff' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>Source</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d6e4ff' }}>Meaning</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['locked', 'Locked script executed directly'],
                  ['mcp:{toolName}', 'MCP tool routed and executed'],
                  ['llm', 'LLM-generated script executed'],
                  ['llm_retry', 'LLM strict-mode retry executed'],
                  ['llm_prefetch', 'LLM script from prefetch pipeline'],
                  ['prefetch_mcp:{toolName}', 'MCP tool script from prefetch pipeline'],
                  ['locked_fallback_mcp:{toolName}', 'Locked script failed, MCP tool fallback succeeded'],
                  ['locked_fallback_llm', 'Locked script failed, LLM fallback succeeded'],
                ].map(([source, meaning]) => (
                  <tr key={source}>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace', fontSize: 10, color: source.startsWith('locked_fallback') ? '#f5222d' : '#333' }}>{source}</td>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 10 }}>{meaning}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* ── Variable Substitution System ── */}
        <div style={{ padding: 16, background: '#f9f0ff', borderRadius: 8, border: '1px solid #d3adf7', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#722ed1' }}>
            <i className="fas fa-exchange-alt" style={{ marginRight: 8 }} />Variable Substitution System (Two-Phase Architecture)
          </h4>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
            <div style={{ flex: 1, minWidth: 220, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #d3adf7' }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#722ed1', marginBottom: 6 }}>
                <i className="fas fa-edit" style={{ marginRight: 6 }} />GenPhase (Script Generation / Locking)
              </div>
              <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
                Variables stored as placeholders (<code style={{ background: '#f5f5f5', padding: '1px 4px', borderRadius: 2 }}>{'{{variableName}}'}</code>) in <code style={{ background: '#f5f5f5', padding: '1px 4px', borderRadius: 2 }}>GenPhase_TestScript</code>. This preserves the template for future runs with different variable values.
              </div>
            </div>
            <div style={{ flex: 1, minWidth: 220, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #722ed1' }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#eb2f96', marginBottom: 6 }}>
                <i className="fas fa-play" style={{ marginRight: 6 }} />ExecPhase (Before Execution)
              </div>
              <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
                Placeholders replaced with actual values from <code style={{ background: '#f5f5f5', padding: '1px 4px', borderRadius: 2 }}>TestCaseVariable</code> table. The replaced script is what gets executed by Playwright.
              </div>
            </div>
          </div>
          <div style={{ marginBottom: 12 }}>
            <div style={{ fontWeight: 600, fontSize: 12, color: '#333', marginBottom: 8 }}>Substitution by Route Type</div>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: '#f9f0ff' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Route Type</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Substitution Strategy</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['LockRoute', 'LockVariableReplacementService replaces variables in Lock table scripts directly + validates unresolved placeholders'],
                  ['AIRoute', 'UnifiedExecutionVariableReplacer replaces {var} in testStepComplete JSON'],
                  ['AIWithLockedRoute', 'Both: unified replacement for AI steps + lock-variable replacement for locked steps + script injection'],
                ].map(([route, strategy]) => (
                  <tr key={route}>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600, fontSize: 10 }}>{route}</td>
                    <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 10 }}>{strategy}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ padding: 10, background: '#fff', borderRadius: 6, border: '1px solid #d3adf7' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#722ed1', marginBottom: 6 }}>Built-in Variables (BuiltinVariableManager)</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {[
                { name: 'timestamp', desc: 'Current Unix timestamp' },
                { name: 'date', desc: 'Current date (yyyy-MM-dd)' },
                { name: 'datetime', desc: 'Current datetime (yyyy-MM-dd HH:mm:ss)' },
                { name: 'randomInt', desc: 'Random integer' },
              ].map((v) => (
                <div key={v.name} style={{ padding: '4px 10px', background: '#f9f0ff', borderRadius: 4, fontSize: 10, border: '1px solid #d3adf7' }}>
                  <code style={{ color: '#722ed1', fontWeight: 600 }}>{'{{'}{v.name}{'}}'}</code> <span style={{ color: '#666' }}>— {v.desc}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* ── Pipeline Prefetch ── */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, border: '1px solid #ffd591', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#fa8c16' }}>
            <i className="fas fa-bolt" style={{ marginRight: 8 }} />Pipeline Prefetch (Two-Layer)
          </h4>
          <div style={{ fontSize: 12, color: '#333', marginBottom: 12, lineHeight: 1.6 }}>
            While step N executes, the engine can <strong>prefetch</strong> the script for step N+1 in parallel, hiding LLM latency:
          </div>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 240, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #69c0ff' }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#1890ff', marginBottom: 6 }}>
                <i className="fas fa-layer-group" style={{ marginRight: 6 }} />Layer 1: Tool Router Prefetch
              </div>
              <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
                <strong>Trigger:</strong> Any step<br />
                <strong>What:</strong> Tool Router + MCP tool call (no HTML needed)<br />
                <strong>Time Saved:</strong> ~3-5s per step<br />
                <strong>Risk:</strong> Low — tool routing does not depend on page state
              </div>
            </div>
            <div style={{ flex: 1, minWidth: 240, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #b37feb' }}>
              <div style={{ fontWeight: 600, fontSize: 12, color: '#722ed1', marginBottom: 6 }}>
                <i className="fas fa-layer-group" style={{ marginRight: 6 }} />Layer 2: LLM Script Prefetch
              </div>
              <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
                <strong>Trigger:</strong> Current step is read-only (verify, check, wait, screenshot)<br />
                <strong>What:</strong> Get HTML + LLM script generation<br />
                <strong>Time Saved:</strong> ~5-15s per step<br />
                <strong>Safety:</strong> Only when page DOM is guaranteed stable (read-only operations)
              </div>
            </div>
          </div>
          <div style={{ marginTop: 10, fontSize: 11, color: '#666', background: '#fff', padding: '8px 10px', borderRadius: 4, border: '1px solid #ffd591' }}>
            <strong>Prefetch Invalidation:</strong> If step N+1 has a <code style={{ background: '#f5f5f5', padding: '1px 4px', borderRadius: 2 }}>LockedStepScript</code> or the page has changed, the prefetched result is discarded and the step falls back to normal execution.
          </div>
        </div>

        {/* ── Performance Characteristics ── */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-tachometer-alt" style={{ marginRight: 8 }} />Performance Characteristics
          </h4>
          <div style={{ fontWeight: 600, fontSize: 12, color: '#333', marginBottom: 8 }}>Per-Step Timing</div>
          <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse', marginBottom: 12 }}>
            <thead>
              <tr style={{ background: '#f6ffed' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Path</th>
                <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>Typical Time</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Breakdown</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['Locked Script', '~3s', 'Execute only — no LLM, no MCP tool call, no network overhead'],
                ['MCP Tool (fresh)', '~7-8s', 'LLM Route (~2s) + Tool Call (~2s) + Download (~0.5s) + Execute (~3s)'],
                ['MCP Tool (prefetched)', '~3s', 'Execute only (routing done in parallel with previous step)'],
                ['LLM Generation', '~10-15s', 'Get HTML (~1s) + LLM Generate (~8-12s) + Execute (~3s)'],
                ['LLM (prefetched)', '~3s', 'Execute only (generation done in parallel with previous step)'],
              ].map(([path, time, breakdown]) => (
                <tr key={path}>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600, fontSize: 10 }}>{path}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', fontFamily: 'monospace', fontSize: 10, color: '#52c41a' }}>{time}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 10 }}>{breakdown}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={{ fontWeight: 600, fontSize: 12, color: '#333', marginBottom: 8 }}>Full Run Timing (37-step test case)</div>
          <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#f6ffed' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Mode</th>
                <th style={{ padding: '6px 8px', textAlign: 'center', borderBottom: '1px solid #b7eb8f' }}>Estimated Time</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #b7eb8f' }}>Notes</th>
              </tr>
            </thead>
            <tbody>
              {[
                ['Run From Start (all AI)', '~5 min', 'Every step goes through LLM routing + MCP tool'],
                ['Run Standard (all locked)', '~2 min', 'Every step uses locked script directly — 2.5x faster'],
                ['Run Standard (mixed)', '~3 min', 'Locked steps ~3s, AI steps ~8s'],
              ].map(([mode, time, notes]) => (
                <tr key={mode}>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600, fontSize: 10 }}>{mode}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', fontFamily: 'monospace', fontSize: 10, color: '#52c41a' }}>{time}</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontSize: 10 }}>{notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* ── Key Design Decisions ── */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-balance-scale" style={{ marginRight: 8 }} />Key Design Decisions
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {[
              { decision: 'Locked script is highest priority', rationale: 'Stability first: verified scripts should always win over AI-generated ones' },
              { decision: 'Three-tier fallback on locked script failure', rationale: 'Guarantees a "second chance" while maintaining stability as the primary path — Run Standard is never less stable than Run From Start' },
              { decision: 'Lock table self-update on fallback success', rationale: 'Prevents infinite fallback loops; the system self-heals so the next run succeeds directly' },
              { decision: 'Two-layer prefetch pipeline', rationale: 'Hides LLM latency without risking stale HTML for mutating steps' },
              { decision: 'Strict mode retry (once only)', rationale: 'Handles Playwright locator ambiguity without infinite loops' },
              { decision: 'Variable replacement failure is non-blocking', rationale: 'Execution continues with original values; better to attempt than to abort' },
              { decision: 'Step failure aborts remaining steps', rationale: 'Prevents cascading errors; remaining steps would operate on unexpected page state' },
              { decision: 'MCP tool fallback condition uses CouldMatchTool only', rationale: 'Removed dependency on step.McpToolCallName — all matching-eligible steps can attempt MCP fallback, not just previously MCP-routed ones' },
            ].map((item) => (
              <div key={item.decision} style={{ display: 'flex', gap: 10, padding: 8, background: '#fff', borderRadius: 6, border: '1px solid #d6e4ff33' }}>
                <div style={{ minWidth: 12, marginTop: 3, color: '#1890ff', fontSize: 10 }}>●</div>
                <div style={{ flex: 1 }}>
                  <div style={{ fontWeight: 600, fontSize: 11, color: '#333', marginBottom: 2 }}>{item.decision}</div>
                  <div style={{ fontSize: 11, color: '#666', lineHeight: 1.5 }}>{item.rationale}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* ── Architecture Decision: Dify Standardization Removal ── */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, border: '1px solid #ffd591', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#fa8c16' }}>
            <i className="fas fa-archway" style={{ marginRight: 8 }} />Architecture Decision: Dify Standardization Removal
          </h4>
          <div style={{ fontSize: 11, color: '#666', lineHeight: 1.6, marginBottom: 12 }}>
            <strong>Status:</strong> Approved (2026-06-19) &nbsp;|&nbsp; <strong>Priority:</strong> P1 &nbsp;|&nbsp; <strong>Spec:</strong> MCPPlaywright-Dify-Standardization-Removal-Spec.md
          </div>

          {/* Problem Statement */}
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, marginBottom: 10, border: '1px solid #ffd59133' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#fa8c16', marginBottom: 6 }}>
              <i className="fas fa-exclamation-triangle" style={{ marginRight: 6 }} />Problem
            </div>
            <div style={{ fontSize: 11, color: '#666', lineHeight: 1.6 }}>
              The Dify <code style={{ background: '#f5f5f5', padding: '1px 4px', borderRadius: 3 }}>StandardTestCase</code> workflow performs 5 functions during Run From Start. Function #2 ("structural processing — optimize to concise technical instructions") <strong>loses critical element descriptors</strong>, causing runtime icon-button mis-clicks.
            </div>
            <div style={{ marginTop: 8, fontSize: 11, fontFamily: 'monospace', color: '#333', background: '#fafafa', padding: 8, borderRadius: 4 }}>
              <div style={{ color: '#52c41a' }}>Raw NL:      Click on the 'plus-circle' icon button</div>
              <div style={{ color: '#f5222d' }}>After LLM:  点击'Create Translation Task'按钮  ← icon class LOST</div>
              <div style={{ color: '#1890ff' }}>Runtime:     Layer 0 text match FAIL → Layer 1 icon match → multiple 'plus' icons → WRONG BUTTON CLICKED</div>
            </div>
          </div>

          {/* Decision Matrix */}
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, marginBottom: 10, border: '1px solid #ffd59133' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#fa8c16', marginBottom: 8 }}>
              <i className="fas fa-list-check" style={{ marginRight: 6 }} />Decision: Keep / Remove / Replace
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>#</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Dify Function</th>
                  <th style={{ padding: '4px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0' }}>Decision</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Rationale</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>1</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Language enforcement (CN/EN)</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#52c41a', fontWeight: 600 }}>KEEP</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Requires LLM; moved to OpenAI direct call</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>2</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Structural processing (optimize)</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#f5222d', fontWeight: 600 }}>REMOVE</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Root cause of icon info loss; audit_dom handles runtime</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>3</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Per-step expectation matching</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#52c41a', fontWeight: 600 }}>KEEP</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Requires LLM to split whole-case ExpectedResult; moved to OpenAI</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>4</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Priority rules (page load first)</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#f5222d', fontWeight: 600 }}>REMOVE</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Runtime wait strategy handles this; static priority is brittle</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px' }}>5</td>
                  <td style={{ padding: '4px 8px' }}>JSON format enforcement</td>
                  <td style={{ padding: '4px 8px', textAlign: 'center', color: '#52c41a', fontWeight: 600 }}>KEEP</td>
                  <td style={{ padding: '4px 8px' }}>Infrastructure need; C# serialization handles this</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Target Architecture */}
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, marginBottom: 10, border: '1px solid #ffd59133' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#fa8c16', marginBottom: 8 }}>
              <i className="fas fa-sitemap" style={{ marginRight: 6 }} />Target Architecture: Lightweight In-Process Standardizer
            </div>
            <div style={{ fontSize: 11, fontFamily: 'monospace', color: '#333', background: '#fafafa', padding: 10, borderRadius: 4, lineHeight: 1.8 }}>
              <div style={{ color: '#69c0ff' }}>Raw NL (TestCaseDetail)</div>
              <div style={{ paddingLeft: 16 }}>↓</div>
              <div style={{ color: '#fa8c16' }}>[Light Standardize: C# + OpenAI]</div>
              <div style={{ paddingLeft: 32 }}>├── 1. Parse numbered list → steps array (C# regex)</div>
              <div style={{ paddingLeft: 32 }}>├── 2. Language enforcement (OpenAI: translate action, <strong style={{ color: '#52c41a' }}>preserve descriptors</strong>)</div>
              <div style={{ paddingLeft: 32 }}>├── 3. Per-step expectation (OpenAI: split whole-case ExpectedResult)</div>
              <div style={{ paddingLeft: 32 }}>└── 4. Format to JSON (C# serialization)</div>
              <div style={{ paddingLeft: 16 }}>↓</div>
              <div style={{ color: '#52c41a' }}>Standardized JSON (TestStepComplete) — preserves original descriptors</div>
            </div>
          </div>

          {/* Before / After Comparison */}
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, marginBottom: 10, border: '1px solid #ffd59133' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#fa8c16', marginBottom: 8 }}>
              <i className="fas fa-exchange-alt" style={{ marginRight: 6 }} />Before / After Comparison
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Dimension</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0', color: '#f5222d' }}>Dify Standardization (Before)</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0', color: '#52c41a' }}>OpenAI Light Standardize (After)</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Timing</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Offline, once per Run From Start</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Offline, once per Run From Start</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>DOM awareness</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>None (no browser)</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>None (no browser)</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Icon info</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', color: '#f5222d' }}><strong>LOST</strong> (semantic transform)</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', color: '#52c41a' }}><strong>Preserved</strong> (verbatim)</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Adaptability</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Static (frozen at standardize time)</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Static (but runtime audit_dom complements)</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Cost</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>5-15s Dify call</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>3-8s OpenAI call</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', fontWeight: 600 }}>Failure mode</td>
                  <td style={{ padding: '4px 8px', color: '#f5222d' }}>Semantic drift, info loss</td>
                  <td style={{ padding: '4px 8px', color: '#52c41a' }}>Descriptor preserved; runtime handles DOM changes</td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Phased Plan */}
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, marginBottom: 10, border: '1px solid #ffd59133' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#fa8c16', marginBottom: 8 }}>
              <i className="fas fa-tasks" style={{ marginRight: 6 }} />Phased Migration Plan
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {[
                { phase: 'P1', name: 'Replace Dify with OpenAI Direct Standardize', priority: 'High', status: 'In Progress', desc: 'Replace StandardizeViaDifyAsync with OpenAI-based standardizer. Stripped-down prompt: language + expectation only, preserve descriptors.' },
                { phase: 'P2', name: 'Remove Dead Dify Standardize Code', priority: 'Medium', status: 'Pending', desc: 'Delete StandardizeViaDifyAsync method + Phase1_StandardizeAsync dead code after P1 validated.' },
                { phase: 'P3', name: 'Evaluate Full Standardization Retirement', priority: 'Low', status: 'Pending', desc: 'Assess whether OpenAI standardize call can be eliminated entirely, letting runtime audit_dom + LLM route handle everything. Requires A/B test.' },
              ].map((p) => (
                <div key={p.phase} style={{ display: 'flex', gap: 10, padding: 8, background: '#fafafa', borderRadius: 4, border: '1px solid #f0f0f0' }}>
                  <div style={{ minWidth: 32, fontWeight: 700, fontSize: 11, color: '#fa8c16' }}>{p.phase}</div>
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600, fontSize: 11, color: '#333', marginBottom: 2 }}>
                      {p.name} <span style={{ marginLeft: 8, fontSize: 10, color: p.priority === 'High' ? '#f5222d' : p.priority === 'Medium' ? '#fa8c16' : '#8c8c8c' }}>[{p.priority}]</span>
                      <span style={{ marginLeft: 8, fontSize: 10, color: p.status === 'In Progress' ? '#1890ff' : '#8c8c8c' }}>({p.status})</span>
                    </div>
                    <div style={{ fontSize: 11, color: '#666', lineHeight: 1.5 }}>{p.desc}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Risk Matrix */}
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, border: '1px solid #ffd59133' }}>
            <div style={{ fontWeight: 600, fontSize: 11, color: '#fa8c16', marginBottom: 8 }}>
              <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />Risk Matrix
            </div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Phase</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Risk</th>
                  <th style={{ padding: '4px 8px', textAlign: 'center', borderBottom: '1px solid #f0f0f0' }}>Complexity</th>
                  <th style={{ padding: '4px 8px', textAlign: 'left', borderBottom: '1px solid #f0f0f0' }}>Mitigation</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>P1</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>OpenAI quality lower than Dify</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#fa8c16' }}>🟡</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Test on 3 cases before full deploy</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>P1</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Existing locked scripts affected</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#52c41a' }}>🟢</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Locked scripts bypass standardization</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>P2</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Hidden caller of removed method</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0', textAlign: 'center', color: '#fa8c16' }}>🟡</td>
                  <td style={{ padding: '4px 8px', borderBottom: '1px solid #f0f0f0' }}>Grep verification before delete</td>
                </tr>
                <tr>
                  <td style={{ padding: '4px 8px', fontWeight: 600 }}>P3</td>
                  <td style={{ padding: '4px 8px' }}>Runtime inference slower than standardize</td>
                  <td style={{ padding: '4px 8px', textAlign: 'center', color: '#f5222d' }}>🔴</td>
                  <td style={{ padding: '4px 8px' }}>A/B test with latency metrics</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        {/* ── Multi-Layer Fallback Chain Diagram ── */}
        <div style={{ padding: 16, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: 'white' }}>
            <i className="fas fa-project-diagram" style={{ marginRight: 8 }} />Complete Fallback Chain — Step Execution
          </h4>
          <div style={{ fontSize: 11, fontFamily: 'monospace', lineHeight: 2, color: '#a0b8cc' }}>
            <div style={{ color: '#69c0ff' }}>Step Execution Request</div>
            <div style={{ paddingLeft: 16 }}>
              <div>├── <span style={{ color: '#95de64' }}>Locked Script</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span></div>
              <div style={{ paddingLeft: 16 }}>
                <div>│       └── <span style={{ color: '#f5222d' }}>Failed</span> ──→ <span style={{ color: '#69c0ff' }}>MCP Tool Re-Route</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span> <span style={{ color: '#ffc53d' }}>(Lock table updated)</span></div>
                <div style={{ paddingLeft: 32 }}>
                  <div>│                           └── <span style={{ color: '#f5222d' }}>Failed</span> ──→ <span style={{ color: '#b37feb' }}>LLM Generation</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span> <span style={{ color: '#ffc53d' }}>(Lock table updated)</span></div>
                  <div style={{ paddingLeft: 48 }}>
                    <div>│                                               └── <span style={{ color: '#f5222d' }}>Failed</span> ──→ <span style={{ color: '#ff4d4f' }}>Step Failed ✗</span></div>
                  </div>
                </div>
              </div>
            </div>
            <div style={{ paddingLeft: 16 }}>
              <div>├── <span style={{ color: '#69c0ff' }}>MCP Tool</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span></div>
              <div style={{ paddingLeft: 16 }}>
                <div>│       └── <span style={{ color: '#f5222d' }}>Failed / Not Supported</span> ──→ <span style={{ color: '#b37feb' }}>LLM Generation</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span></div>
                <div style={{ paddingLeft: 32 }}>
                  <div>│                                               └── <span style={{ color: '#fa8c16' }}>Strict Mode Violation</span> ──→ <span style={{ color: '#b37feb' }}>LLM Retry</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span></div>
                  <div style={{ paddingLeft: 48 }}>
                    <div>│                                                                            └── <span style={{ color: '#f5222d' }}>Failed</span> ──→ <span style={{ color: '#ff4d4f' }}>Step Failed ✗</span></div>
                  </div>
                </div>
              </div>
            </div>
            <div style={{ paddingLeft: 16 }}>
              <div>└── <span style={{ color: '#b37feb' }}>LLM Generation</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓</span></div>
              <div style={{ paddingLeft: 16 }}>
                <div>        └── <span style={{ color: '#fa8c16' }}>Strict Mode Violation</span> ──→ <span style={{ color: '#b37feb' }}>LLM Retry</span> ──→ <span style={{ color: '#52c41a' }}>Success ✓ / Failed ✗</span></div>
              </div>
            </div>
          </div>
        </div>

        {/* ── FastPath (Phase 2) — Closed-Loop Learning ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-bolt" style={{ marginRight: 4, color: '#ffc53d' }} />CapabilityLearned FastPath (Phase 2) — Closed-Loop Learning
          </h4>

          {/* Pipeline diagram */}
          <div style={{ fontSize: 11, fontFamily: 'monospace', lineHeight: 2, color: '#a0b8cc', marginBottom: 16 }}>
            <div style={{ color: '#69c0ff', fontWeight: 600, marginBottom: 8 }}>Step Execution Pipeline — first phase that fills scriptBase64 wins</div>
            <div style={{ paddingLeft: 16 }}>
              <div>┌── <span style={{ color: '#95de64' }}>Phase 1: VerifyEngine</span> <span style={{ color: '#666' }}>(verify steps only)</span></div>
              <div>│    └── universal_verify_executor / locked verify</div>
              <div>├── <span style={{ color: '#ffc53d', fontWeight: 700 }}>Phase 2: FastPath (CapabilityLearned)</span> <span style={{ color: '#ffc53d' }}>← THIS</span></div>
              <div>│    └── Query (Project, Context, Action, TargetType) + Label gate</div>
              <div>│    └── Hit (Confidence ≥ 0.5) → structured_intent_executor</div>
              <div>│    └── Miss → fall through to Phase 3</div>
              <div>├── <span style={{ color: '#1890ff' }}>Phase 3: LockedScript</span> <span style={{ color: '#666' }}>(from DB LockTestCaseQueryEntity)</span></div>
              <div>│    └── BLOCKED when: isVerifyStep OR runMode=&quot;start&quot;</div>
              <div>└── <span style={{ color: '#b37feb' }}>Phase 4: LLM Routing</span> <span style={{ color: '#666' }}>(OpenAI Function Calling → MCP tool)</span></div>
              <div style={{ paddingLeft: 32, color: '#666' }}>→ McpExecuteScript → L1 verify → P1 verify gate</div>
              <div style={{ paddingLeft: 32, color: '#666' }}>→ On failure: HealRouter → retry (AutoHeal / DefaultRetry)</div>
            </div>
          </div>

          {/* Entry conditions */}
          <div style={{ background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '12px 16px', marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 6 }}>
              <i className="fas fa-check-circle" style={{ marginRight: 6 }} />Entry Conditions (ALL must be true)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7 }}>
              <code style={{ color: '#ffc53d' }}>string.IsNullOrEmpty(scriptBase64)</code> — Phase 1 didn't fill it<br />
              <code style={{ color: '#ffc53d' }}>!isVerifyStep</code> — verify steps use VerifyEngine<br />
              <code style={{ color: '#ffc53d' }}>_projectId &gt; 0</code> — project must be known<br />
              <code style={{ color: '#ffc53d' }}>string.IsNullOrEmpty(step.LockedStepScript)</code> — no locked script available<br />
              <code style={{ color: '#ffc53d' }}>!isRangePickerStep</code> — RangePicker needs pre-route
            </div>
          </div>

          {/* Four-tuple + Label gate */}
          <div style={{ background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px', marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
              <i className="fas fa-filter" style={{ marginRight: 6 }} />Query: Four-Tuple + Label Gate
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7 }}>
              <strong style={{ color: '#69c0ff' }}>Four-tuple</strong>: (Project, Context, Action, TargetType) — topN=1, filters by TargetType to avoid click:button matching click:link<br />
              <strong style={{ color: '#69c0ff' }}>Confidence check</strong>: ≥ 0.5 → proceed; &lt; 0.5 → fall through to Phase 3/4<br />
              <strong style={{ color: '#69c0ff' }}>Label gate</strong> (bidirectional): both have label → must match (case-insensitive); one has, other doesn't → SKIP (mismatch); neither has label → ALLOW (e.g., navigate)<br />
              <strong style={{ color: '#69c0ff' }}>Value merge</strong>: inject current step's Value/Label into cached IntentHintJson (prevents stale cached values); clear steps force value=&quot;&quot;
            </div>
          </div>

          {/* Closed-loop diagram */}
          <div style={{ background: 'rgba(250,173,20,0.12)', border: '1px solid rgba(250,173,20,0.3)', borderRadius: 10, padding: '12px 16px', marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#ffc53d', marginBottom: 8 }}>
              <i className="fas fa-sync-alt" style={{ marginRight: 6 }} />Closed-Loop: Hit → Strengthen / Miss → Delete → Re-sediment
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'stretch' }}>
              <div style={{ flex: 1, minWidth: 140, background: 'rgba(82,196,26,0.15)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(82,196,26,0.4)' }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: '#95de64', marginBottom: 4 }}>✓ Success</div>
                <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                  <code>StrengthenAsync</code><br />
                  Confidence +0.15 (max 1.0)<br />
                  HitCount++<br />
                  <span style={{ color: '#ffc53d' }}>→ More likely to hit next time</span>
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', color: '#4a5568', fontSize: 16 }}>↻</div>
              <div style={{ flex: 1, minWidth: 140, background: 'rgba(245,34,45,0.15)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(245,34,45,0.4)' }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: '#ff7875', marginBottom: 4 }}>✗ Failure (after retry)</div>
                <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                  <code>DeleteAsync</code> (soft-delete)<br />
                  Next query (<code>BaseIsDelete=0</code>) → MISS<br />
                  <span style={{ color: '#ffc53d' }}>→ Falls through to LLM</span>
                </div>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', color: '#4a5568', fontSize: 16 }}>→</div>
              <div style={{ flex: 1, minWidth: 140, background: 'rgba(114,46,209,0.15)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(114,46,209,0.4)' }}>
                <div style={{ fontSize: 10, fontWeight: 700, color: '#b37feb', marginBottom: 4 }}>↻ Re-sediment</div>
                <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                  LLM routing succeeds<br />
                  <code>UpsertAsync</code> (Source=&quot;verified_run&quot;)<br />
                  Fresh record → fast-path can hit again
                </div>
              </div>
            </div>
            <div style={{ fontSize: 10, color: '#666', marginTop: 8, fontStyle: 'italic' }}>
              Note: Delete fires only after retry exhaustion. If FastPath fails but HealRouter retry succeeds (LLM script), the capability is NOT deleted — retry success = temporary page state, not fundamentally broken.
            </div>
          </div>

          {/* Known failure modes (fixed) */}
          <div style={{ background: 'rgba(245,34,45,0.08)', border: '1px solid rgba(245,34,45,0.3)', borderRadius: 10, padding: '12px 16px', marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#ff7875', marginBottom: 8 }}>
              <i className="fas fa-bug" style={{ marginRight: 6 }} />Known Failure Modes (All Fixed)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7 }}>
              <strong style={{ color: '#ff7875' }}>① FastPath overrides LockedScript</strong> — Fixed: added <code>string.IsNullOrEmpty(step.LockedStepScript)</code> to entry condition. Locked script = human/AI-approved → must take priority.<br />
              <strong style={{ color: '#ff7875' }}>② Label mismatch</strong> — Fixed: strict bidirectional label matching. Prevents &quot;Audit Logs&quot; tab capability being used for &quot;Max Txn Combos&quot; tab (same four-tuple).<br />
              <strong style={{ color: '#ff7875' }}>③ Stale value reuse</strong> — Fixed: value merge + clear detection. Prevents Step 3 &quot;Fill&quot; cached value being reused by Step 5 &quot;Clear&quot;.<br />
              <strong style={{ color: '#ff7875' }}>④ Unsupported action in template</strong> — Fixed: added scroll action support to page_template.py.tpl (defense-in-depth).<br />
              <strong style={{ color: '#ff7875' }}>⑤ RangePicker value split</strong> — Fixed: skip FastPath for RangePicker steps (contains '~' + 'date picker'/'range picker').
            </div>
          </div>

          {/* Monitoring */}
          <div style={{ background: 'rgba(24,144,255,0.08)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
              <i className="fas fa-chart-line" style={{ marginRight: 6 }} />Monitoring (backend log grep patterns)
            </div>
            <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, fontFamily: 'monospace' }}>
              <span style={{ color: '#95de64' }}>[StepExecutor-FastPath].*CapabilityLearned HIT</span> — fast-path hit rate<br />
              <span style={{ color: '#ffc53d' }}>[StepExecutor-FastPath].*SKIP</span> — fast-path misses (label mismatch, low confidence)<br />
              <span style={{ color: '#ff7875' }}>[StepExecutor-FastPath].*deleted cap#</span> — closed-loop delete (auto-removal on failure)<br />
              <span style={{ color: '#b37feb' }}>source=learned:cap#</span> — execution source tracking
            </div>
          </div>
        </div>
      </div>
    ),
  },
  {
    id: 'mcp-waiting-strategy',
    icon: 'fas fa-hourglass-half',
    name: 'MCP Tool Waiting Strategy',
    completed: 6,
    total: 6,
    overview: 'Migrated to McpGuide - Executor Architecture tab. All MCP tool waiting strategy content has been consolidated into the McpGuide page.',
    capabilities: [
      'Migrated to McpGuide - Executor Architecture - Section 6: MCP Tool Waiting Strategy',
    ],
    architecture: 'See McpGuide page',
    specs: [],
    extraContent: (
      <div style={{ padding: 16, background: '#f6f8fa', borderRadius: 8, border: '1px solid #d1d5da', textAlign: 'center' }}>
        <i className='fas fa-external-link-alt' style={{ fontSize: 24, color: '#1890ff', marginBottom: 8 }} />
        <p style={{ fontSize: 13, color: '#666', margin: '8px 0 0 0' }}>
          This section has been migrated to the <strong>McpGuide</strong> page -
          <strong> Executor Architecture</strong> tab - Section 6: MCP Tool Waiting Strategy.
        </p>
      </div>
    ),
  },
  {
    id: 'runtime-optimization',
    icon: 'fas fa-bolt',
    name: 'Runtime Optimization & Pipeline Prefetch',
    completed: 3,
    total: 3,
    overview: 'The Runtime Optimization system accelerates test execution while preserving stability as the top priority. It employs a two-layer pipeline prefetch strategy to overlap LLM inference with script execution, a strict-mode auto-retry mechanism to self-heal locator failures, and prompt-level guardrails to prevent ambiguous selectors at the source.',
    capabilities: [
      'Two-layer pipeline prefetch (Tool Router + LLM script generation)',
      'Read-only step detection for safe HTML prefetch decisions',
      'Tool Router result cache (same action → 0ms instead of 3-5s LLM call)',
      'Strict mode violation auto-retry with error context injection',
      'Prompt guardrails against ambiguous :has-text()+:visible selectors',
      'Prefetch miss fallback to normal generation path (zero correctness risk)',
    ],
    architecture: 'ExecuteAllStepsAsync → PrefetchNextStepScriptAsync (Layer1: Tool Router, Layer2: LLM) → ExecuteSingleStepAsync (consume prefetch or generate fresh)',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* ── Performance Baseline ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-clock" /> Per-Step Execution Timeline (Before Optimization)
          </h4>
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 8 }}>
            <div style={{ width: 40, fontSize: 10, color: '#aaa', textAlign: 'right', paddingRight: 8 }}>Step N</div>
            <div style={{ width: '12%', background: '#1a6b4a', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Get HTML ~2s</div>
            <div style={{ width: '50%', background: '#8b5e1a', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>LLM Generate Script ~5-15s</div>
            <div style={{ width: '20%', background: '#1a4a8b', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Execute Script ~1-5s</div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 12 }}>
            <div style={{ width: 40, fontSize: 10, color: '#aaa', textAlign: 'right', paddingRight: 8 }}>Step N+1</div>
            <div style={{ width: '12%', background: '#1a6b4a', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Get HTML ~2s</div>
            <div style={{ width: '50%', background: '#8b5e1a', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>LLM Generate Script ~5-15s</div>
            <div style={{ width: '20%', background: '#1a4a8b', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Execute Script ~1-5s</div>
          </div>
          <div style={{ fontSize: 11, color: '#888' }}>Total: ~16-44s for 2 steps (fully serial)</div>
        </div>

        {/* ── Pipeline Prefetch Timeline ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-bolt" /> Per-Step Execution Timeline (After Pipeline Prefetch)
          </h4>
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 8 }}>
            <div style={{ width: 40, fontSize: 10, color: '#aaa', textAlign: 'right', paddingRight: 8 }}>Step N</div>
            <div style={{ width: '12%', background: '#1a6b4a', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Get HTML</div>
            <div style={{ width: '50%', background: '#8b5e1a', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>LLM Generate Script</div>
            <div style={{ width: '20%', background: '#1a4a8b', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Execute Script</div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 4, position: 'relative' }}>
            <div style={{ width: 40, fontSize: 10, color: 'transparent', textAlign: 'right', paddingRight: 8 }}>.</div>
            <div style={{ width: '62%', fontSize: 10, color: '#888', textAlign: 'center' }}>↳ Prefetch N+1 runs in parallel during Step N execution</div>
            <div style={{ width: '20%', background: '#5a1a8b', padding: '4px 8px', borderRadius: 4, fontSize: 9, textAlign: 'center', color: '#ddd' }}>Prefetch</div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 12 }}>
            <div style={{ width: 40, fontSize: 10, color: '#aaa', textAlign: 'right', paddingRight: 8 }}>Step N+1</div>
            <div style={{ width: '20%', background: '#1a8b5e', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Use Prefetch ✓</div>
            <div style={{ width: '20%', background: '#1a4a8b', padding: '4px 8px', borderRadius: 4, fontSize: 10, textAlign: 'center' }}>Execute Script</div>
          </div>
          <div style={{ fontSize: 11, color: '#888' }}>Total: ~8-22s for 2 steps (prefetch saves 5-15s per step)</div>
        </div>

        {/* ── Two-Layer Prefetch Strategy ── */}
        <div style={{ padding: 20, background: '#f6ffed', borderRadius: 12, marginBottom: 16, border: '1px solid #b7eb8f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-layer-group" style={{ color: '#52c41a' }} /> Two-Layer Prefetch Strategy
          </h4>

          {/* Layer 1 */}
          <div style={{ background: '#e6f7ff', borderRadius: 8, padding: 12, marginBottom: 12, border: '1px solid #91d5ff' }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: '#0050b3', marginBottom: 6 }}>
              Layer 1 — Tool Router Prefetch (HTML-independent, always safe)
            </div>
            <div style={{ fontSize: 12, color: '#333', lineHeight: 1.6 }}>
              Invokes LLM Function Calling to determine which MCP tool matches the next step description.
              This does <strong>not</strong> depend on the current page state — it only analyzes the step&apos;s natural language action.
              Saves ~3-5s per step (the Tool Router LLM call that would otherwise happen during step execution).
            </div>
            <div style={{ marginTop: 8, fontSize: 11, color: '#666' }}>
              <strong>Applicable:</strong> All step types (click, navigate, verify, input, etc.)
            </div>
          </div>

          {/* Layer 2 */}
          <div style={{ background: '#fff7e6', borderRadius: 8, padding: 12, marginBottom: 12, border: '1px solid #ffd591' }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: '#ad6800', marginBottom: 6 }}>
              Layer 2 — LLM Script Prefetch (HTML-dependent, read-only steps only)
            </div>
            <div style={{ fontSize: 12, color: '#333', lineHeight: 1.6 }}>
              Fetches current page HTML and invokes LLM to generate a Playwright script for the next step.
              This is <strong>only safe</strong> when the current step is a read-only operation (verify, check, wait, assert, screenshot),
              because read-only steps do not change the page DOM. For mutating steps (click, navigate, input),
              the prefetched HTML would be stale, leading to a high probability of script failure and wasted LLM tokens.
              Saves ~5-15s per step when applicable.
            </div>
            <div style={{ marginTop: 8, fontSize: 11, color: '#666' }}>
              <strong>Applicable:</strong> Only when current step is read-only (verify, check, wait, assert, confirm, screenshot, observe, ensure)
            </div>
          </div>

          {/* Decision Matrix */}
          <div style={{ fontSize: 12, color: '#333' }}>
            <strong>Scenario Decision Matrix:</strong>
          </div>
          <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 8, fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fafafa' }}>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Scenario</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>Layer 1</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>Layer 2</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>Time Saved</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>verify → verify (same page)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>✅ Hit</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>✅ Hit</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~8-20s</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>click → verify (DOM changed)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>✅ Hit</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#999' }}>⏭ Skip</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~3-5s</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>navigate → operate (page changed)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>✅ Hit</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#999' }}>⏭ Skip</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~3-5s</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>login → operate (full redirect)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>✅ Hit</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#999' }}>⏭ Skip</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~3-5s</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* ── Strict Mode Auto-Retry ── */}
        <div style={{ padding: 20, background: '#fff1f0', borderRadius: 12, marginBottom: 16, border: '1px solid #ffa39e' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-redo" style={{ color: '#f5222d' }} /> Strict Mode Auto-Retry
          </h4>
          <div style={{ fontSize: 12, color: '#333', lineHeight: 1.8 }}>
            When an LLM-generated Playwright script fails with a <code>strict mode violation</code> error
            (i.e., a locator matched multiple elements), the system automatically:
          </div>
          <ol style={{ fontSize: 12, color: '#333', lineHeight: 2, paddingLeft: 20, margin: '8px 0' }}>
            <li>Detects the strict mode error from the execution result</li>
            <li>Re-fetches the current page HTML (DOM may have changed since initial generation)</li>
            <li>Re-invokes LLM with <strong>error context injection</strong> — the original error message and failed script are passed as <code>previousFailureDetails</code> and <code>previousFailedSteps</code></li>
            <li>Executes the regenerated script (max 1 retry to avoid infinite loops)</li>
          </ol>
          <div style={{ background: '#fff', borderRadius: 6, padding: 10, fontSize: 11, border: '1px solid #e8e8e8' }}>
            <strong>Why not full ReAct mode?</strong> ReAct (Observe→Decide→Act→Observe…) would solve locator ambiguity
            more thoroughly, but each step would require 2-3 additional LLM calls, doubling execution time.
            The auto-retry approach is a pragmatic middle ground: it self-heals the most common failure mode
            (ambiguous locators) with at most 1 extra LLM call, and only when needed.
          </div>
        </div>

        {/* ── Prompt Guardrails ── */}
        <div style={{ padding: 20, background: '#f9f0ff', borderRadius: 12, marginBottom: 16, border: '1px solid #d3adf7' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-shield-alt" style={{ color: '#722ed1' }} /> Prompt Guardrails (Prevention &gt; Cure)
          </h4>
          <div style={{ fontSize: 12, color: '#333', lineHeight: 1.8 }}>
            The system prompt for Playwright script generation includes explicit rules to prevent ambiguous selectors at the source:
          </div>
          <ul style={{ fontSize: 12, color: '#333', lineHeight: 2, paddingLeft: 20, margin: '8px 0' }}>
            <li><strong>Banned:</strong> <code>:has-text(&apos;...&apos;):visible</code> — matches too many elements, triggers strict mode</li>
            <li><strong>Required:</strong> Combine tag name, stable class, or parent container to narrow scope</li>
            <li><strong>Preferred:</strong> <code>page.get_by_role(&quot;button&quot;, name=&quot;CREATE NEW&quot;, exact=True)</code></li>
            <li><strong>Preferred:</strong> <code>page.locator(&apos;button.home-btn__create:has-text(&quot;CREATE NEW&quot;)&apos;)</code></li>
          </ul>
        </div>

        {/* ── Safety Guarantees ── */}
        <div style={{ padding: 20, background: '#e6f7ff', borderRadius: 12, marginBottom: 16, border: '1px solid #91d5ff' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-check-circle" style={{ color: '#1890ff' }} /> Safety Guarantees (Stability First)
          </h4>
          <ul style={{ fontSize: 12, color: '#333', lineHeight: 2, paddingLeft: 20, margin: 0 }}>
            <li><strong>Prefetch miss → normal generation:</strong> If prefetch is unavailable or stale, the system falls back to the standard path with zero correctness impact</li>
            <li><strong>Locked steps bypass prefetch:</strong> Steps with verified LockedStepScript execute directly, no LLM calls needed</li>
            <li><strong>Retry limit = 1:</strong> Strict mode auto-retry runs at most once to prevent infinite loops</li>
            <li><strong>Step failure terminates chain:</strong> If a step fails (even after retry), all subsequent steps are marked as skipped</li>
            <li><strong>LLM call retry = 3:</strong> Transient API failures are retried up to 3 times with exponential backoff</li>
          </ul>
        </div>

        {/* ── Tool Router Cache ── */}
        <div style={{ padding: 20, background: '#fcffe6', borderRadius: 12, marginBottom: 16, border: '1px solid #eaff8f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-database" style={{ color: '#a0d911' }} /> Tool Router Cache (Eliminate Redundant LLM Calls)
          </h4>
          <div style={{ fontSize: 12, color: '#333', lineHeight: 1.8 }}>
            The Tool Router uses LLM Function Calling to match step descriptions to MCP tools (~3-5s per call).
            However, many test cases share identical step actions (e.g., &quot;Navigate to project list&quot;,
            &quot;Click CREATE NEW button&quot;). The cache stores route results keyed by step description,
            so repeated actions hit the cache instantly instead of calling LLM again.
          </div>
          <ul style={{ fontSize: 12, color: '#333', lineHeight: 2, paddingLeft: 20, margin: '8px 0' }}>
            <li><strong>Cache key:</strong> Step description (case-insensitive, trimmed)</li>
            <li><strong>Cache capacity:</strong> 256 entries with simple eviction (clear half when full)</li>
            <li><strong>Scope:</strong> Process-level static cache — shared across all test runs in the same backend instance</li>
            <li><strong>Benefit:</strong> Same action in different test cases or re-runs → 0ms instead of 3-5s</li>
          </ul>
        </div>

        {/* ── Full Run Pipeline Optimization Map ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-map" /> Full Run Pipeline — Optimization Map
          </h4>
          <div style={{ fontSize: 11, lineHeight: 1.8 }}>
            <div style={{ marginBottom: 8 }}>
              <span style={{ color: '#52c41a', fontWeight: 600 }}>Phase 0: Route Decision</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~0ms (DB query, no optimization needed)</span>
            </div>
            <div style={{ marginBottom: 8 }}>
              <span style={{ color: '#52c41a', fontWeight: 600 }}>Phase 0.5: Variable Replacement</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~50-200ms (DB queries, no optimization needed)</span>
            </div>
            <div style={{ marginBottom: 8 }}>
              <span style={{ color: '#52c41a', fontWeight: 600 }}>Phase 1: Standardization</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~5-15s (LLM call) → Skipped for LockRoute/Standard mode</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Already optimized</span>
            </div>
            <div style={{ marginBottom: 8 }}>
              <span style={{ color: '#52c41a', fontWeight: 600 }}>Phase 2: Login</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~10-30s (MCP + browser) → Session pool reuse avoids re-login</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Already optimized</span>
            </div>
            <div style={{ marginBottom: 8 }}>
              <span style={{ color: '#faad14', fontWeight: 600 }}>Phase 3: Step Execution (MAIN BOTTLENECK)</span>
            </div>
            <div style={{ marginLeft: 16, marginBottom: 4 }}>
              <span style={{ color: '#69c0ff' }}>├ Tool Router:</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~3-5s per step → </span>
              <span style={{ color: '#52c41a' }}>Cache hit = 0ms</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Implemented</span>
            </div>
            <div style={{ marginLeft: 16, marginBottom: 4 }}>
              <span style={{ color: '#69c0ff' }}>├ Get Page HTML:</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~1-2s per step → </span>
              <span style={{ color: '#faad14' }}>Prefetch (read-only steps)</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Implemented</span>
            </div>
            <div style={{ marginLeft: 16, marginBottom: 4 }}>
              <span style={{ color: '#69c0ff' }}>├ LLM Script Generation:</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~5-15s per step → </span>
              <span style={{ color: '#52c41a' }}>Prefetch (read-only) + Locked steps = 0ms</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Implemented</span>
            </div>
            <div style={{ marginLeft: 16, marginBottom: 4 }}>
              <span style={{ color: '#69c0ff' }}>├ Execute Script:</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~1-5s per step → </span>
              <span style={{ color: '#999' }}>Cannot optimize (browser-bound)</span>
            </div>
            <div style={{ marginLeft: 16, marginBottom: 4 }}>
              <span style={{ color: '#69c0ff' }}>└ Strict Mode Retry:</span>
              <span style={{ color: '#888', marginLeft: 8 }}>+5-15s on failure → </span>
              <span style={{ color: '#52c41a' }}>Auto-retry with error context</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Implemented</span>
            </div>
            <div style={{ marginBottom: 8 }}>
              <span style={{ color: '#52c41a', fontWeight: 600 }}>Phase 4: Close Browser</span>
              <span style={{ color: '#888', marginLeft: 8 }}>~2-5s → Session pool keeps browser alive for reuse</span>
              <span style={{ color: '#faad14', marginLeft: 8 }}>✅ Already optimized</span>
            </div>
          </div>
        </div>

        {/* ── Future Optimization Ideas ── */}
        <div style={{ padding: 20, background: '#fff0f6', borderRadius: 12, marginBottom: 16, border: '1px solid #ffadd2' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-lightbulb" style={{ color: '#eb2f96' }} /> Future Optimization Ideas (Stability-First Prioritization)
          </h4>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fafafa' }}>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Optimization</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>Time Saved</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>Stability Risk</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Description</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>HTML Smart Truncation</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~2-5s/step</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>Low</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Send only relevant DOM subtree instead of full HTML (3000 chars today). LLM generates more accurate locators with focused context.</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Step Script Cache</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~5-15s/step</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#faad14' }}>Medium</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Cache LLM-generated scripts by (action + HTML hash). Same action on same page → reuse script. Risk: dynamic content may invalidate cache.</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Streaming LLM Response</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~2-4s/step</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>Low</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Use OpenAI streaming to start executing script before full response arrives. Requires partial script validation.</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Parallel Step Execution</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~50% total</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#f5222d' }}>High</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Run independent steps in parallel tabs. Risk: shared browser state, race conditions. Only safe for truly isolated steps.</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Fast Model for Tool Router</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>~2-3s/step</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#52c41a' }}>Low</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Use a faster/cheaper model (e.g., gpt-4.1-mini) for Tool Router decisions, keep gpt-4.1 for script generation only.</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* ── Source Files ── */}
        <div style={{ padding: 12, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff' }}>
          <div style={{ fontSize: 12, color: '#333' }}>
            <strong>Source Files:</strong>
          </div>
          <div style={{ marginTop: 6, fontSize: 11, color: '#666', lineHeight: 1.8 }}>
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs
            </code>
            — Pipeline prefetch + strict mode retry<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorToolRouter.cs
            </code>
            — Layer 1 Tool Router + route cache<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business/AIMCPPlaywright/Orchestrator/Prompts/02-GeneratePlaywrightScript-System.txt
            </code>
            — Prompt guardrails
          </div>
        </div>
      </div>
    ),
  },
  {
    id: 'batch-run-scheduling',
    icon: 'fas fa-project-diagram',
    name: 'Batch Run Scheduling Mechanism',
    completed: 3,
    total: 4,
    overview: 'The Batch Run Scheduling Mechanism ensures that test cases with variable dependencies execute in the correct order. It introduces a Deferred state so that the queue itself encodes execution order — the consumer (AutoJob) is oblivious to dependency logic. Independent cases run in parallel immediately; dependent cases wait for upstream completion before becoming consumable.',
    capabilities: [
      'Deferred state: dependent cases blocked until upstream finishes',
      'Downstream trigger: upstream completion automatically releases downstream cases',
      'Dependency edge persistence: DB-backed dependency graph per batch run',
      'Circular dependency fallback: timeout force-release for deadlocked cases',
    ],
    architecture: 'DependencyResolver (topo sort) → EnqueueService (NoStart/Deferred) → AutoJob (picks NoStart only) → DownstreamTrigger (Deferred→NoStart)',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* ── Problem Statement ── */}
        <div style={{ padding: 20, background: '#fff1f0', borderRadius: 12, marginBottom: 16, border: '1px solid #ffa39e' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-exclamation-triangle" /> Problem: Parallel Queue Has No Order Guarantee
          </h4>
          <div style={{ fontSize: 12, color: '#333', lineHeight: 1.8 }}>
            In Batch Run, all cases enter the queue as <code>NoStart</code> simultaneously. AutoJob picks cases by Priority+Time — it cannot distinguish &quot;ready to run&quot; from &quot;waiting for upstream&quot;. The old <code>CheckBatchDependenciesAsync</code> used a fragile skip-and-retry approach (skip up to 10 times, then force execute), leading to:
          </div>
          <ul style={{ fontSize: 12, color: '#333', lineHeight: 2, paddingLeft: 20, margin: '8px 0' }}>
            <li><strong>Variable not ready:</strong> Dependent case runs before upstream produces Out variables</li>
            <li><strong>Wasted cycles:</strong> Repeated skip attempts consume AutoJob slots</li>
            <li><strong>Forced execution:</strong> After 10 skips, the system forces execution regardless of dependency status</li>
          </ul>
        </div>

        {/* ── State Machine ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: '#69c0ff', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-random" /> State Machine: New Deferred State
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'center' }}>
            {/* Row 1: Normal flow */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
              <div style={{ background: '#1a1a2e', border: '2px solid #8c8c8c', borderRadius: 8, padding: '8px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 10, color: '#8c8c8c' }}>NoRun</div>
                <div style={{ fontSize: 9, color: '#555' }}>0</div>
              </div>
              <div style={{ color: '#8c8c8c', fontSize: 18 }}>→</div>
              <div style={{ background: '#1a3a1a', border: '2px solid #52c41a', borderRadius: 8, padding: '8px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 10, color: '#52c41a', fontWeight: 600 }}>NoStart</div>
                <div style={{ fontSize: 9, color: '#389e0d' }}>1 — Ready</div>
              </div>
              <div style={{ color: '#1890ff', fontSize: 18 }}>→</div>
              <div style={{ background: '#1a2a3a', border: '2px solid #1890ff', borderRadius: 8, padding: '8px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 10, color: '#1890ff', fontWeight: 600 }}>Running</div>
                <div style={{ fontSize: 9, color: '#096dd9' }}>2</div>
              </div>
              <div style={{ color: '#8c8c8c', fontSize: 18 }}>→</div>
              <div style={{ background: '#2a1a1a', border: '2px solid #8c8c8c', borderRadius: 8, padding: '8px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 10, color: '#8c8c8c', fontWeight: 600 }}>Finished</div>
                <div style={{ fontSize: 9, color: '#595959' }}>3</div>
              </div>
            </div>
            {/* Row 2: Deferred flow */}
            <div style={{ fontSize: 11, color: '#faad14', margin: '4px 0' }}>── New: Deferred Path ──</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
              <div style={{ background: '#3a2a0a', border: '2px solid #faad14', borderRadius: 8, padding: '8px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 10, color: '#faad14', fontWeight: 600 }}>Deferred</div>
                <div style={{ fontSize: 9, color: '#d48806' }}>4 — Waiting</div>
              </div>
              <div style={{ color: '#faad14', fontSize: 18 }}>→</div>
              <div style={{ background: '#1a3a1a', border: '2px solid #52c41a', borderRadius: 8, padding: '8px 16px', textAlign: 'center', minWidth: 80 }}>
                <div style={{ fontSize: 10, color: '#52c41a', fontWeight: 600 }}>NoStart</div>
                <div style={{ fontSize: 9, color: '#389e0d' }}>1 — Released</div>
              </div>
              <div style={{ color: '#8c8c8c', fontSize: 11, marginLeft: 12 }}>(upstream completes → trigger)</div>
            </div>
          </div>
          <div style={{ marginTop: 16, fontSize: 11, color: '#888', lineHeight: 1.8 }}>
            <strong style={{ color: '#faad14' }}>Key Insight:</strong> AutoJob only picks <code style={{ color: '#52c41a' }}>NoStart</code> cases. <code style={{ color: '#faad14' }}>Deferred</code> cases are invisible to AutoJob — no skip logic needed. The queue itself encodes the execution order.
          </div>
        </div>

        {/* ── Component Responsibility ── */}
        <div style={{ padding: 20, background: '#f6ffed', borderRadius: 12, marginBottom: 16, border: '1px solid #b7eb8f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-sitemap" style={{ color: '#52c41a' }} /> Component Responsibility (Clean Separation)
          </h4>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fafafa' }}>
                <th style={{ border: '1px solid #e8e8e8', padding: 8, textAlign: 'left' }}>Component</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 8, textAlign: 'left' }}>Responsibility</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 8, textAlign: 'left' }}>Does NOT Do</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, fontWeight: 600, color: '#1890ff' }}>DependencyResolver</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8 }}>Build dependency graph, topological sort, cycle detection</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, color: '#999' }}>Execute cases, set run status</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, fontWeight: 600, color: '#52c41a' }}>EnqueueService</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8 }}>Build schedule, set NoStart/Deferred, persist dependency edges</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, color: '#999' }}>Resolve dependencies, execute cases</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, fontWeight: 600, color: '#faad14' }}>SmartExecutionScheduler</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8 }}>Execute schedule: independent ∥, dependent serial</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, color: '#999' }}>Resolve dependencies, set run status, business logic</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, fontWeight: 600, color: '#722ed1' }}>AutoJob</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8 }}>Pick NoStart cases, execute via Orchestrator</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, color: '#999' }}>Check dependencies, resolve order</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, fontWeight: 600, color: '#f5222d' }}>DownstreamTrigger</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8 }}>On upstream Finished → check downstream → Deferred→NoStart</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 8, color: '#999' }}>Execute cases, resolve dependencies</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* ── End-to-End Flow ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: '#52c41a', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-stream" /> End-to-End Batch Run Flow
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {/* Phase 1: Enqueue */}
            <div style={{ background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 8 }}>
                <i className="fas fa-sign-in-alt" style={{ marginRight: 6 }} />Phase 1: Enqueue — Queue Encodes Order
              </div>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(82,196,26,0.1)', borderRadius: 6, padding: '8px 10px', border: '1px solid rgba(82,196,26,0.3)' }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: '#52c41a', marginBottom: 4 }}>Independent Cases</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    → RunStatus = <strong style={{ color: '#52c41a' }}>NoStart</strong><br />
                    AutoJob can pick immediately<br />
                    Run in parallel (16 concurrent)
                  </div>
                </div>
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(250,173,20,0.1)', borderRadius: 6, padding: '8px 10px', border: '1px solid rgba(250,173,20,0.3)' }}>
                  <div style={{ fontSize: 10, fontWeight: 600, color: '#faad14', marginBottom: 4 }}>Dependent Cases</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    → RunStatus = <strong style={{ color: '#faad14' }}>Deferred</strong><br />
                    AutoJob skips automatically<br />
                    + Dependency edges written to DB
                  </div>
                </div>
              </div>
            </div>
            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>
            {/* Phase 2: AutoJob */}
            <div style={{ background: 'rgba(114,46,209,0.12)', border: '1px solid rgba(114,46,209,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#b37feb', marginBottom: 8 }}>
                <i className="fas fa-cog" style={{ marginRight: 6 }} />Phase 2: AutoJob — Unchanged Consumer
              </div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                <code style={{ color: '#b37feb' }}>SELECT TOP 1 WHERE RunStatus=NoStart</code> — Deferred cases are invisible.<br />
                No skip logic, no retry, no CheckBatchDependenciesAsync. Pure FIFO consumption.
              </div>
            </div>
            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>
            {/* Phase 3: Trigger */}
            <div style={{ background: 'rgba(245,34,45,0.12)', border: '1px solid rgba(245,34,45,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#ff7875', marginBottom: 8 }}>
                <i className="fas fa-bolt" style={{ marginRight: 6 }} />Phase 3: Downstream Trigger — Cascade Release
              </div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                When Case A finishes → <code style={{ color: '#ff7875' }}>DownstreamTrigger.OnUpstreamFinishedAsync()</code><br />
                → Mark A&apos;s edges as IsResolved=true<br />
                → For each downstream case D: check if ALL upstreams of D are resolved<br />
                → If yes: D transitions <strong style={{ color: '#faad14' }}>Deferred</strong> → <strong style={{ color: '#52c41a' }}>NoStart</strong><br />
                → AutoJob picks D on next cycle
              </div>
            </div>
          </div>
        </div>

        {/* ── Scenario Matrix ── */}
        <div style={{ padding: 20, background: '#e6f7ff', borderRadius: 12, marginBottom: 16, border: '1px solid #91d5ff' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-th" style={{ color: '#1890ff' }} /> Five Execution Scenarios
          </h4>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fafafa' }}>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Scenario</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Entry Point</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center' }}>Dependency</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>AutoJob</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Single Run</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>ExecuteTestCaseDirect</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#999' }}>None</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Direct Orchestrator call</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Run From Start</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>ExecuteTestCaseDirect (start)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#999' }}>None</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Direct + re-standardize</td>
              </tr>
              <tr>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>Run Standard</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>ExecuteTestCaseDirect (standard)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#999' }}>None</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Direct + locked steps</td>
              </tr>
              <tr style={{ background: '#fffbe6' }}>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600, color: '#d48806' }}>Batch Run</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Suite.BatchRun</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#f5222d', fontWeight: 600 }}>Full</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>NoStart/Deferred + Trigger</td>
              </tr>
              <tr style={{ background: '#fffbe6' }}>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600, color: '#d48806' }}>Batch Lock</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Suite.BatchRun (lock)</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'center', color: '#f5222d', fontWeight: 600 }}>Full</td>
                <td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Same + lock mode</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* ── Test Case Matrix ── */}
        <div style={{ padding: 20, background: '#fff7e6', borderRadius: 12, marginBottom: 16, border: '1px solid #ffd591' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-vial" style={{ color: '#faad14' }} /> Full Matrix Test Cases
          </h4>

          {/* Scheduling TCs */}
          <div style={{ marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#1890ff', marginBottom: 6 }}>Scheduling (TC-S / TC-B)</div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left', width: 60 }}>ID</th>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left' }}>Scenario</th>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left' }}>Expected</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['TC-S01', 'Single case, no dep', 'NoStart→Running→Finished, no Deferred'],
                  ['TC-S02', 'Run From Start', 'NoStart→Running→Finished, re-standardize'],
                  ['TC-S03', 'Run Standard', 'NoStart→Running→Finished, locked steps'],
                  ['TC-B01', 'Batch, all independent (5 cases)', 'All 5 → NoStart immediately, parallel'],
                  ['TC-B02', 'Linear chain A→B→C', 'A:NoStart, B/C:Deferred → cascade release'],
                  ['TC-B03', 'Diamond A→B,C; B+C→D', 'A:NoStart → B+C:NoStart → D:NoStart'],
                  ['TC-B04', 'Mixed: A,B indep; C deps on A', 'A,B:NoStart; C:Deferred → A done → C:NoStart'],
                  ['TC-B05', 'Circular A→B→C→A', 'All Deferred → timeout → force NoStart'],
                  ['TC-B06', 'Upstream fails A→B', 'A:Finished(fail), B stays Deferred'],
                  ['TC-B07', 'Partial fail A→C, B→C; A fails', 'C stays Deferred (needs both A+B)'],
                  ['TC-B08', 'Large batch (50+ cases)', '40:NoStart parallel, 10:Deferred cascade'],
                ].map(([id, scenario, expected]) => (
                  <tr key={id}>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4, fontWeight: 600, fontFamily: 'monospace' }}>{id}</td>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4 }}>{scenario}</td>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4 }}>{expected}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Trigger TCs */}
          <div style={{ marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#f5222d', marginBottom: 6 }}>Trigger (TC-T)</div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left', width: 60 }}>ID</th>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left' }}>Scenario</th>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left' }}>Expected</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['TC-T01', 'Single upstream completes A→B', 'B: Deferred→NoStart within 1s'],
                  ['TC-T02', 'Multi-upstream partial A→C, B→C; only A done', 'C stays Deferred'],
                  ['TC-T03', 'Multi-upstream all done A→C, B→C', 'C: Deferred→NoStart'],
                  ['TC-T04', 'Chain trigger A→B→C', 'Cascading triggers work correctly'],
                  ['TC-T05', 'No downstream (A has none)', 'No-op, no errors'],
                  ['TC-T06', 'Concurrent triggers A→C, B→C simultaneously', 'C: Deferred→NoStart once (no duplicate)'],
                ].map(([id, scenario, expected]) => (
                  <tr key={id}>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4, fontWeight: 600, fontFamily: 'monospace' }}>{id}</td>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4 }}>{scenario}</td>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4 }}>{expected}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Edge Case TCs */}
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#722ed1', marginBottom: 6 }}>Edge Cases (TC-E)</div>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
              <thead>
                <tr style={{ background: '#fafafa' }}>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left', width: 60 }}>ID</th>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left' }}>Scenario</th>
                  <th style={{ border: '1px solid #e8e8e8', padding: 4, textAlign: 'left' }}>Expected</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['TC-E01', 'Empty suite (0 cases)', 'No enqueue, no errors'],
                  ['TC-E02', 'All cases circular A→B→A', 'Timeout → force NoStart for both'],
                  ['TC-E03', 'Dep on non-existent case (9999)', 'Deferred → timeout → force NoStart'],
                  ['TC-E04', 'Server restart mid-batch', 'Deferred persists in DB, trigger re-evaluates'],
                  ['TC-E05', 'Duplicate batch run same suite', 'Separate RunHistory records, no interference'],
                ].map(([id, scenario, expected]) => (
                  <tr key={id}>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4, fontWeight: 600, fontFamily: 'monospace' }}>{id}</td>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4 }}>{scenario}</td>
                    <td style={{ border: '1px solid #e8e8e8', padding: 4 }}>{expected}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* ── Dependency Edge Data Model ── */}
        <div style={{ padding: 20, background: '#f9f0ff', borderRadius: 12, marginBottom: 16, border: '1px solid #d3adf7' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-database" style={{ color: '#722ed1' }} /> Dependency Edge Persistence (TestCaseDependencyEdge)
          </h4>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fafafa' }}>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Field</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Type</th>
                <th style={{ border: '1px solid #e8e8e8', padding: 6, textAlign: 'left' }}>Description</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>RunBatchGuid</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>string</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Batch identifier</td></tr>
              <tr><td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>TestCaseId</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>long (StringJsonConverter)</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>The dependent (downstream) case</td></tr>
              <tr><td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>UpstreamCaseId</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>long (StringJsonConverter)</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>The upstream case this depends on</td></tr>
              <tr><td style={{ border: '1px solid #e8e8e8', padding: 6, fontWeight: 600 }}>IsResolved</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>bool</td><td style={{ border: '1px solid #e8e8e8', padding: 6 }}>Whether the upstream has finished</td></tr>
            </tbody>
          </table>
          <div style={{ marginTop: 12, fontSize: 11, color: '#722ed1', background: 'rgba(114,46,209,0.08)', padding: 8, borderRadius: 6 }}>
            <strong>Trigger Logic:</strong> When Case A Finishes → UPDATE IsResolved=true WHERE UpstreamCaseId=A → SELECT TestCaseId GROUP BY HAVING all resolved → Deferred→NoStart
          </div>
        </div>

        {/* ── Source Files ── */}
        <div style={{ padding: 12, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff' }}>
          <div style={{ fontSize: 12, color: '#333' }}>
            <strong>Source Files:</strong>
          </div>
          <div style={{ marginTop: 6, fontSize: 11, color: '#666', lineHeight: 1.8 }}>
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Enum/AIMCPPlaywright/TestCaseRunStatus.cs
            </code>
            — Deferred = 4 state<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Entity/AIMCPPlaywright/TestCaseDependencyEdgeEntity.cs
            </code>
            — Dependency edge entity<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs
            </code>
            — Enqueue with NoStart/Deferred<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business/AIMCPPlaywright/DownstreamTriggerService.cs
            </code>
            — Upstream completion trigger<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs
            </code>
            — Pure scheduler (independent ∥, dependent serial)<br />
            <code style={{ background: '#f5f5f5', padding: '2px 6px', borderRadius: 3 }}>
              YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs
            </code>
            — Removed CheckBatchDependenciesAsync, integrated trigger
          </div>
        </div>
      </div>
    ),
  },

  {
    id: 'browser-session-management',
    icon: 'fas fa-window-restore',
    name: 'Browser Session Pool & Crash Recovery',
    completed: 4,
    total: 4,
    overview: 'A robust browser lifecycle management system built on Playwright that provides session pooling, per-user isolation, concurrent page access control, and automatic crash recovery. The system ensures browser processes are efficiently reused across test runs while maintaining strict isolation boundaries between users and environments.',
    capabilities: [
      'Session Pool: user+environment keyed browser instance reuse with ref counting',
      'Concurrent Page Control: per-runGuid page locks preventing race conditions',
      'Crash Detection: page "close" event listener triggers automatic session rebuild',
      'Session Rebuild: close crashed browser → create new browser+context → re-login → restore state',
      'Graceful Teardown: ref-count aware cleanup preventing premature browser closure',
      'Login Reuse: session-based cookie/context reuse eliminating repeated logins',
    ],
    architecture: 'SessionPool[session_key] → Browser+Context → Pages[runGuid] → _page_locks[runGuid] → _rebuild_session on crash',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* Session Pool Architecture */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-cubes" style={{ marginRight: 8 }} />Session Pool Architecture
          </h4>
          <div style={{ fontFamily: 'monospace', fontSize: 11, background: '#0a1a2f', color: '#a0d8ef', padding: 16, borderRadius: 6, lineHeight: 1.8 }}>
{`SessionEntry {
  browser: Browser          // Playwright browser instance
  context: BrowserContext    // Isolated browser context
  pages: Dict[str, Page]    // {runGuid: Page} per-test pages
  ref_count: int            // Active test count using this session
  state: SessionState       // ACTIVE | CLOSING | CLOSED
  videos: Dict[str, str]    // {runGuid: video_path} recordings
  last_active: float        // Timestamp for idle cleanup
  config: SessionConfig     // Login URL, credentials, env settings
}

SessionPool {
  session_pool: Dict[session_key, SessionEntry]    // {user+envId: Entry}
  runGuid_to_session: Dict[runGuid, session_key]   // Reverse index
  _session_locks: Dict[session_key, asyncio.Lock]  // Session-level mutex
  _page_locks: Dict[runGuid, asyncio.Lock]         // Page-level mutex
}

session_key = f"{credential_hash}_{environment_id}"`}
          </div>
        </div>

        {/* Lifecycle Flow */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-route" style={{ marginRight: 8 }} />Session Lifecycle
          </h4>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            {[
              { step: '1', label: 'Acquire Session', desc: 'Lookup by session_key, create if not exists', color: '#1890ff' },
              { step: '2', label: 'Create Page', desc: 'New page under context, register runGuid', color: '#52c41a' },
              { step: '3', label: 'Execute Test', desc: 'Run test steps with page_lock protection', color: '#722ed1' },
              { step: '4', label: 'Release Page', desc: 'Close page, decrement ref_count', color: '#fa8c16' },
              { step: '5', label: 'Release Session', desc: 'If ref_count=0 and idle, schedule cleanup', color: '#eb2f96' },
            ].map((item) => (
              <div key={item.step} style={{ flex: 1, minWidth: 140, padding: 12, background: '#fff', borderRadius: 6, border: `1px solid ${item.color}33` }}>
                <div style={{ fontSize: 18, fontWeight: 700, color: item.color, marginBottom: 4 }}>{item.step}</div>
                <div style={{ fontSize: 12, fontWeight: 600, color: '#333', marginBottom: 2 }}>{item.label}</div>
                <div style={{ fontSize: 10, color: '#666' }}>{item.desc}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Crash Recovery */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-ambulance" style={{ marginRight: 8 }} />Crash Recovery Pipeline
          </h4>
          <div style={{ fontFamily: 'monospace', fontSize: 11, background: '#fff', padding: 16, borderRadius: 6, lineHeight: 2.0, border: '1px solid #ffa39e' }}>
{`1. DETECT   → page.on("close") fires when browser tab crashes
2. VALIDATE  → Check if session still exists in pool
3. QUARANTINE→ Mark session state = CLOSING (prevent new acquires)
4. CLEANUP   → _close_session(): close old browser process
5. REBUILD   → _rebuild_session():
               a. Create new Browser instance
               b. Create new BrowserContext
               c. Execute login flow (_try_session_reuse_login)
               d. If login fails → remove session from pool
               e. If login succeeds → update session_pool entry
6. RESTORE   → New pages can be created under rebuilt session
7. NOTIFY    → Calling test receives error, can retry`}
          </div>
        </div>

        {/* Concurrency Control */}
        <div style={{ padding: 16, background: '#f9f0ff', borderRadius: 8, border: '1px solid #d3adf7', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#722ed1' }}>
            <i className="fas fa-lock" style={{ marginRight: 8 }} />Concurrency Control
          </h4>
          <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#f9f0ff' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Lock Type</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Scope</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #d3adf7' }}>Purpose</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ background: '#fff' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>_session_locks</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Per session_key</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Serialize session creation/rebuild, prevent duplicate browsers</td>
              </tr>
              <tr style={{ background: '#fafafa' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>_page_locks</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Per runGuid</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Serialize page operations, prevent concurrent step execution on same page</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* Key Design Decisions */}
        <div style={{ padding: 16, background: '#fffbe6', borderRadius: 8, border: '1px solid #ffe58f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#d48806' }}>
            <i className="fas fa-lightbulb" style={{ marginRight: 8 }} />Key Design Decisions
          </h4>
          <ul style={{ fontSize: 12, color: '#4a5568', lineHeight: 2.0, paddingLeft: 20, margin: 0 }}>
            <li><strong>Session Key = credential_hash + environment_id</strong> — Ensures same user+env always gets the same browser, enabling login reuse and cookie persistence</li>
            <li><strong>Reference Counting</strong> — Browser only closed when ref_count reaches 0 and idle timeout expires, preventing premature teardown while other tests are running</li>
            <li><strong>Page-Level Locking</strong> — Each test run gets its own Page with exclusive lock; multiple tests can share one Browser/Context concurrently without interference</li>
            <li><strong>Crash = Rebuild, Not Fail</strong> — When browser crashes, the system rebuilds the session automatically rather than failing all queued tests</li>
            <li><strong>Login Re-Execution</strong> — After crash rebuild, login flow is re-executed to restore authenticated state; if login fails, session is removed from pool</li>
          </ul>
        </div>
      </div>
    ),
  },
  {
    id: 'self-healing-portability',
    icon: 'fas fa-shield-heart',
    name: 'Self-Healing Engine & Script Portability',
    completed: 6,
    total: 6,
    overview: 'Migrated to McpGuide - Executor Architecture tab. All self-healing engine and script portability content has been consolidated into the McpGuide page.',
    capabilities: [
      'Migrated to McpGuide - Executor Architecture - Section 7: Self-Healing Engine',
    ],
    architecture: 'See McpGuide page',
    specs: [],
    extraContent: (
      <div style={{ padding: 16, background: '#f6f8fa', borderRadius: 8, border: '1px solid #d1d5da', textAlign: 'center' }}>
        <i className='fas fa-external-link-alt' style={{ fontSize: 24, color: '#1890ff', marginBottom: 8 }} />
        <p style={{ fontSize: 13, color: '#666', margin: '8px 0 0 0' }}>
          This section has been migrated to the <strong>McpGuide</strong> page -
          <strong> Executor Architecture</strong> tab - Section 7: Self-Healing Engine.
        </p>
      </div>
    ),
  },
  {
    id: 'login-architecture',
    icon: 'fas fa-sign-in-alt',
    name: 'Login Strategy Router & Authentication',
    completed: 2,
    total: 4,
    overview: 'A strategy-pattern based login system that routes authentication to project-specific login strategies based on the target URL hostname. Each project (OneForma, Flow, UPS, Intune) has its own login strategy class implementing the BaseLoginStrategy interface, encapsulating project-specific selectors, OTP/MFA flows, and dashboard detection logic. The LoginRouter acts as the single entry point, matching URL hostnames against a strategy registry to select the correct login flow.',
    capabilities: [
      'Strategy Pattern: BaseLoginStrategy abstract interface with do_login() + get_dashboard_indicators()',
      'URL-Based Routing: LoginRouter matches hostname against _STRATEGY_REGISTRY (no manual project selection)',
      'OneForma OTP Login: Element UI form + TOTP (pyotp) + MFA Trust/Continue flow',
      'Flow Login: Ant Design form + username/password + dashboard redirect',
      'Session Reuse: _is_already_logged_in() checks dashboard indicators before re-login',
      'Recoverable vs Fatal Errors: OTP timeout = recoverable (retry), wrong credentials = fatal (destroy session)',
      'Parallel Project Handlers: Separate project_handlers/ system for popup/noise dismissal (independent of login)',
    ],
    architecture: 'C# Orchestrator → MCP tool "login" → PlaywrightManager.login_to_site() → LoginRouter.route(url) → Strategy.do_login()',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* ── Login Architecture Flow Diagram ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-sign-in-alt" style={{ marginRight: 4 }} />Login Architecture Flow — Strategy Router
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {/* Layer 1: C# Backend */}
            <div style={{ background: 'rgba(114,46,209,0.12)', border: '1px solid rgba(114,46,209,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#b37feb', marginBottom: 6 }}>
                <i className="fas fa-server" style={{ marginRight: 6 }} />Layer 1: C# Backend (Orchestrator)
              </div>
              <div style={{ fontFamily: 'monospace', fontSize: 10, color: '#a0b8cc', lineHeight: 1.8, background: 'rgba(0,0,0,0.3)', padding: '8px 10px', borderRadius: 6 }}>
{`CaseExecutionOrchestrator
  └─ Phase2_LoginAsync(targetUrl)
       └─ OrchestratorMcpService.McpLogin()
            └─ MCP JSON-RPC → tool="login" { target_url, runGuid }`}
              </div>
              <div style={{ marginTop: 6, fontSize: 10, color: '#8c8c8c' }}>
                <i className="fas fa-info-circle" style={{ marginRight: 4 }} />C# is project-agnostic — it just calls the MCP <code style={{ color: '#b37feb' }}>login</code> tool with a URL. No project-specific logic here.
              </div>
            </div>

            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼ <span style={{ fontSize: 10, color: '#8c8c8c' }}>HTTP JSON-RPC (port 8002)</span></div>

            {/* Layer 2: MCP Tool Layer */}
            <div style={{ background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
                <i className="fas fa-plug" style={{ marginRight: 6 }} />Layer 2: MCP Tool Layer (playwright_tools.py)
              </div>
              <div style={{ fontFamily: 'monospace', fontSize: 10, color: '#a0b8cc', lineHeight: 1.8, background: 'rgba(0,0,0,0.3)', padding: '8px 10px', borderRadius: 6 }}>
{`@mcp.tool()
async def login(target_url, runGuid):
    return await manager.login_to_site(target_url, runGuid)`}
              </div>
              <div style={{ marginTop: 6, fontSize: 10, color: '#8c8c8c' }}>
                <i className="fas fa-info-circle" style={{ marginRight: 4 }} />Generic entry point — delegates to <code style={{ color: '#69c0ff' }}>login_to_site()</code> in PlaywrightManager.
              </div>
            </div>

            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

            {/* Layer 3: PlaywrightManager */}
            <div style={{ background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 6 }}>
                <i className="fas fa-cogs" style={{ marginRight: 6 }} />Layer 3: PlaywrightManager (playwright_manager.py)
              </div>
              <div style={{ fontFamily: 'monospace', fontSize: 10, color: '#a0b8cc', lineHeight: 1.8, background: 'rgba(0,0,0,0.3)', padding: '8px 10px', borderRadius: 6 }}>
{`async def login_to_site(self, target_url, runGuid):
    1. _create_session(runGuid)           → Create/reuse browser session
    2. _navigate_with_retry(page, url)    → Go to login URL
    3. _is_already_logged_in(page)       → Check dashboard indicators
       └─ If already logged in → return success (skip login)
    4. LoginRouter.route(target_url)     → ★ THE ROUTING POINT ★
       └─ strategy.do_login(page, ...)   → Execute project-specific login`}
              </div>
              <div style={{ marginTop: 6, fontSize: 10, color: '#8c8c8c' }}>
                <i className="fas fa-info-circle" style={{ marginRight: 4 }} />Session reuse: if dashboard indicators are detected, login is skipped entirely.
              </div>
            </div>

            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼ <span style={{ fontSize: 10, color: '#8c8c8c' }}>Strategy Pattern</span></div>

            {/* Layer 4: LoginRouter + Strategies */}
            <div style={{ background: 'rgba(235,47,150,0.12)', border: '1px solid rgba(235,47,150,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#ff85c0', marginBottom: 8 }}>
                <i className="fas fa-route" style={{ marginRight: 6 }} />Layer 4: LoginRouter + Strategy Registry (login/)
              </div>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                {/* LoginRouter */}
                <div style={{ flex: '0 0 100%', background: 'rgba(0,0,0,0.3)', borderRadius: 6, padding: '8px 10px', marginBottom: 4 }}>
                  <div style={{ fontFamily: 'monospace', fontSize: 10, color: '#ff85c0', lineHeight: 1.8 }}>
{`LoginRouter.route(url):
    hostname = urlparse(url).hostname
    for pattern, strategy in _STRATEGY_REGISTRY:
        if hostname matches pattern:
            return strategy   ← cached instance
    return OneFormaLoginStrategy  ← default fallback`}
                  </div>
                </div>

                {/* Strategy: OneForma */}
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(24,144,255,0.08)', borderRadius: 6, padding: '8px 10px', border: '1px solid rgba(24,144,255,0.2)' }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: '#69c0ff', marginBottom: 4 }}>
                    <i className="fas fa-globe" style={{ marginRight: 4 }} />OneFormaLoginStrategy
                  </div>
                  <div style={{ fontSize: 9, color: '#8c8c8c', marginBottom: 4 }}>oneforma.com, stg-web.oneforma</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    <div>1. Fill email + password (Element UI)</div>
                    <div>2. Click Login button</div>
                    <div>3. Wait OTP input (3 retries × 15s)</div>
                    <div>4. Fill TOTP via <code>pyotp.TOTP(secret)</code></div>
                    <div>5. Submit OTP</div>
                    <div>6. Wait URL change</div>
                    <div>7. Check MFA page → Click Trust</div>
                    <div>8. Wait dashboard indicators</div>
                  </div>
                </div>

                {/* Strategy: Flow */}
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(82,196,26,0.08)', borderRadius: 6, padding: '8px 10px', border: '1px solid rgba(82,196,26,0.2)' }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: '#95de64', marginBottom: 4 }}>
                    <i className="fas fa-globe" style={{ marginRight: 4 }} />FlowLoginStrategy
                  </div>
                  <div style={{ fontSize: 9, color: '#8c8c8c', marginBottom: 4 }}>flow.centific.com, flow.microsoft.com</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    <div>1. Fill username (Ant Design)</div>
                    <div>2. Fill password</div>
                    <div>3. Click Login button</div>
                    <div>4. Wait dashboard redirect</div>
                    <div>5. Verify dashboard indicators</div>
                  </div>
                </div>

                {/* Strategy: UPS (planned) */}
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(250,140,22,0.08)', borderRadius: 6, padding: '8px 10px', border: '1px dashed rgba(250,140,22,0.4)' }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: '#ffa940', marginBottom: 4 }}>
                    <i className="fas fa-globe" style={{ marginRight: 4 }} />UpsLoginStrategy <span style={{ fontSize: 8, background: 'rgba(250,140,22,0.2)', padding: '1px 4px', borderRadius: 3 }}>PLANNED</span>
                  </div>
                  <div style={{ fontSize: 9, color: '#8c8c8c', marginBottom: 4 }}>ups.com</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    <div>1. UPS SSO redirect flow</div>
                    <div>2. Fill credentials</div>
                    <div>3. Handle SSO redirect</div>
                    <div>4. Wait dashboard</div>
                  </div>
                </div>

                {/* Strategy: Intune (planned) */}
                <div style={{ flex: 1, minWidth: 200, background: 'rgba(114,46,209,0.08)', borderRadius: 6, padding: '8px 10px', border: '1px dashed rgba(114,46,209,0.4)' }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: '#b37feb', marginBottom: 4 }}>
                    <i className="fas fa-globe" style={{ marginRight: 4 }} />IntuneLoginStrategy <span style={{ fontSize: 8, background: 'rgba(114,46,209,0.2)', padding: '1px 4px', borderRadius: 3 }}>PLANNED</span>
                  </div>
                  <div style={{ fontSize: 9, color: '#8c8c8c', marginBottom: 4 }}>intune.microsoft.com</div>
                  <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                    <div>1. Microsoft SSO flow</div>
                    <div>2. Fill credentials</div>
                    <div>3. Handle MFA (if prompted)</div>
                    <div>4. Wait Intune dashboard</div>
                  </div>
                </div>
              </div>
            </div>

            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

            {/* Layer 5: Project Handlers (parallel) */}
            <div style={{ background: 'rgba(255,197,61,0.12)', border: '1px solid rgba(255,197,61,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#ffc53d', marginBottom: 6 }}>
                <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />Layer 5: Project Handlers (Parallel — Popup &amp; Noise Control)
              </div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6, marginBottom: 6 }}>
                Runs <strong>in parallel</strong> with login strategies. Handles popup dismissal, noise element hiding, and business dialog detection. Independent routing via <code>get_adapter_for_url(url)</code>.
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[
                  { name: 'OneFormaSiteAdapter', domain: 'oneforma.com', color: '#69c0ff' },
                  { name: 'FlowSiteAdapter', domain: 'flow.centific.com', color: '#95de64' },
                  { name: 'UpsSiteAdapter', domain: 'ups.com', color: '#ffa940' },
                  { name: 'IntuneSiteAdapter', domain: 'intune.microsoft.com', color: '#b37feb' },
                ].map((h) => (
                  <div key={h.name} style={{ flex: 1, minWidth: 120, background: 'rgba(0,0,0,0.3)', borderRadius: 4, padding: '6px 8px', border: `1px solid ${h.color}33` }}>
                    <div style={{ fontSize: 10, fontWeight: 600, color: h.color }}>{h.name}</div>
                    <div style={{ fontSize: 9, color: '#8c8c8c' }}>{h.domain}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* ── OneForma OTP Login Detail ── */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-key" style={{ marginRight: 8 }} />OneForma OTP Login Flow (Detail)
          </h4>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            {[
              { step: '1', label: 'Email + Password', desc: 'Element UI form fill', color: '#1890ff' },
              { step: '2', label: 'Click Login', desc: 'Submit credentials', color: '#52c41a' },
              { step: '3', label: 'Wait OTP Input', desc: '3 retries × 15s timeout', color: '#fa8c16' },
              { step: '4', label: 'Fill TOTP', desc: 'pyotp.TOTP(secret).now()', color: '#722ed1' },
              { step: '5', label: 'Submit OTP', desc: 'Click verify button', color: '#eb2f96' },
              { step: '6', label: 'Wait URL Change', desc: 'Navigation to dashboard', color: '#13c2c2' },
              { step: '7', label: 'MFA Check', desc: 'Click Trust/Continue if needed', color: '#f5222d' },
              { step: '8', label: 'Dashboard', desc: 'Verify indicators present', color: '#1890ff' },
            ].map((item) => (
              <div key={item.step} style={{ flex: 1, minWidth: 110, padding: 10, background: '#fff', borderRadius: 6, border: `1px solid ${item.color}33` }}>
                <div style={{ fontSize: 16, fontWeight: 700, color: item.color, marginBottom: 2 }}>{item.step}</div>
                <div style={{ fontSize: 11, fontWeight: 600, color: '#333', marginBottom: 2 }}>{item.label}</div>
                <div style={{ fontSize: 9, color: '#666' }}>{item.desc}</div>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 12, padding: '8px 10px', background: '#fffbe6', borderRadius: 4, border: '1px solid #ffe58f', fontSize: 11, color: '#d48806', lineHeight: 1.6 }}>
            <strong>OTP Selector:</strong> <code style={{ background: '#f5f5f5', padding: '1px 4px', borderRadius: 3 }}>input[class='el-input__inner'][type='text'][placeholder='Six digit code']</code><br />
            <strong>MFA Handling:</strong> After OTP submit, system checks for MFA page (6 buttons × 3s = 18s scan). If Trust/Continue button found, click it to complete authentication.
          </div>
        </div>

        {/* ── Error Classification ── */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-exclamation-triangle" style={{ marginRight: 8 }} />Error Classification: Recoverable vs Fatal
          </h4>
          <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#fff1f0' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Error Type</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Classification</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Action</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ background: '#fff' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>OTP Timeout</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#fa8c16', fontWeight: 600 }}>Recoverable</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Preserve session, retry OTP generation</td>
              </tr>
              <tr style={{ background: '#fafafa' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Navigation Timeout</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#fa8c16', fontWeight: 600 }}>Recoverable</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Preserve session, retry navigation</td>
              </tr>
              <tr style={{ background: '#fff' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Wrong Credentials</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#f5222d', fontWeight: 600 }}>Fatal</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Destroy session, no retry</td>
              </tr>
              <tr style={{ background: '#fafafa' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>Browser Crash</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#f5222d', fontWeight: 600 }}>Fatal</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}>Destroy session, trigger session rebuild</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* ── File Structure ── */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#52c41a' }}>
            <i className="fas fa-folder-tree" style={{ marginRight: 8 }} />Login Module File Structure
          </h4>
          <div style={{ fontFamily: 'monospace', fontSize: 11, background: '#0a1a2f', color: '#95de64', padding: 16, borderRadius: 6, lineHeight: 1.8 }}>
{`src/playwright_server/login/
├── __init__.py              ← LoginRouter (route by URL hostname)
├── base_login.py            ← BaseLoginStrategy (abstract interface)
│   └── do_login()           ← abstract method
│   └── get_dashboard_indicators()  ← abstract method
├── oneforma_login.py        ← OneFormaLoginStrategy (Element UI + OTP + MFA)
├── flow_login.py            ← FlowLoginStrategy (Ant Design + username/password)
├── ups_login.py             ← UpsLoginStrategy (UPS SSO) [PLANNED]
├── intune_login.py          ← IntuneLoginStrategy (Microsoft SSO) [PLANNED]
└── README.md               ← Architecture docs [PLANNED]`}
          </div>
        </div>

        {/* ── Key Design Decisions ── */}
        <div style={{ padding: 16, background: '#fffbe6', borderRadius: 8, border: '1px solid #ffe58f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#d48806' }}>
            <i className="fas fa-lightbulb" style={{ marginRight: 8 }} />Key Design Decisions
          </h4>
          <ul style={{ fontSize: 12, color: '#4a5568', lineHeight: 2.0, paddingLeft: 20, margin: 0 }}>
            <li><strong>URL-Based Routing, Not Name-Based</strong> — LoginRouter matches hostname, not a <code>projectName</code> parameter. This eliminates the need for C# to know about project types.</li>
            <li><strong>Strategy Pattern with Shared Interface</strong> — All strategies implement <code>BaseLoginStrategy</code> with <code>do_login()</code> and <code>get_dashboard_indicators()</code>. Adding a new project = adding one file.</li>
            <li><strong>Session Reuse Before Login</strong> — <code>_is_already_logged_in()</code> checks dashboard indicators before attempting login. If session cookies are still valid, login is skipped entirely.</li>
            <li><strong>OTP via TOTP Library</strong> — OneForma uses <code>pyotp.TOTP(secret_key).now()</code> to generate OTP codes, eliminating manual OTP entry. Secret key is stored in config.</li>
            <li><strong>Parallel Popup Handling</strong> — Project handlers (popup/noise) run independently of login strategies. They share the same URL-based routing pattern but serve different concerns.</li>
            <li><strong>Dead Code Cleanup (P0)</strong> — Old inline OTP login code in <code>playwright_manager.py</code> (165 lines) is dead code, duplicated by <code>oneforma_login.py</code>. Scheduled for deletion to prevent confusion.</li>
          </ul>
        </div>
      </div>
    ),
  },
  {
    id: 'extensibility-architecture',
    icon: 'fas fa-puzzle-piece',
    name: 'Extensibility & New Project Onboarding',
    completed: 2,
    total: 4,
    overview: 'A plug-in oriented architecture that lets new projects (OneForma, Flow, UPS, Intune, …) and new UI frameworks (Element Plus, Ant Design, Naive UI, …) be onboarded without modifying core engines. Each project contributes a thin adapter (login strategy + site handler + UI framework selectors), while the Orchestrator, MCP tool registry, Form/Table/Page executors, and PlaywrightManager remain project-agnostic. The Navigation Verification Rule (NVR) and audit_dom diagnostic mode are reusable across all projects.',
    capabilities: [
      'Plug-in Discovery: LoginRouter + SiteAdapter registry keyed by URL hostname',
      'Semantic Locators: context/column/row/label — no project-specific selectors in executors',
      'Multi-UI-Framework: Element Plus + Ant Design selectors coexist; new framework = add selector group',
      'Discrete Assembly: LLM is the orchestrator, executors are CLI-like commands assembled per run',
      'NVR (Navigation Verification Rule): reusable URL-change verification for any SPA navigation',
      'audit_dom Dual Mode: summary (<2KB) for fast diagnosis, full (~50KB) for failure forensics',
      'Idempotent Retry: C# retries check URL state before re-issuing navigation actions',
      'Zero-Touch Onboarding: new project = 1 strategy file + 1 handler file + selector config',
    ],
    architecture: 'C# Orchestrator (project-agnostic) → MCP Tool Registry (generic verbs) → PlaywrightManager → Executor (Form/Table/Page) + LoginRouter + SiteAdapter',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* ── Layered Plug-in Architecture ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-layer-group" style={{ marginRight: 4 }} />Layered Plug-in Architecture — What Changes vs What Stays
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {/* Layer 1: Stable Core */}
            <div style={{ background: 'rgba(82,196,26,0.12)', border: '1px solid rgba(82,196,26,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#95de64', marginBottom: 6 }}>
                <i className="fas fa-lock" style={{ marginRight: 6 }} />Stable Core (Project-Agnostic — DO NOT touch when onboarding)
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[
                  { name: 'C# Orchestrator', desc: 'CaseExecutionOrchestrator + StepExecutor', file: 'Orchestrator/' },
                  { name: 'MCP Tool Registry', desc: 'Generic verbs: click, fill, navigate, audit_dom', file: 'nl_tools_registry.py' },
                  { name: 'PlaywrightManager', desc: 'Session pool, execute_script, dismiss_popups', file: 'playwright_manager.py' },
                  { name: 'Executors', desc: 'Form/Table/Page — semantic locators only', file: '*_executor.py' },
                ].map((c) => (
                  <div key={c.name} style={{ flex: 1, minWidth: 180, background: 'rgba(0,0,0,0.3)', borderRadius: 6, padding: '8px 10px', border: '1px solid rgba(82,196,26,0.2)' }}>
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#95de64' }}>{c.name}</div>
                    <div style={{ fontSize: 10, color: '#a0b8cc', marginTop: 2 }}>{c.desc}</div>
                    <div style={{ fontSize: 9, color: '#8c8c8c', marginTop: 4, fontFamily: 'monospace' }}>{c.file}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼ <span style={{ fontSize: 10, color: '#8c8c8c' }}>Plug-in interface (URL hostname routing)</span></div>

            {/* Layer 2: Plug-in Slots */}
            <div style={{ background: 'rgba(24,144,255,0.12)', border: '1px solid rgba(24,144,255,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#69c0ff', marginBottom: 6 }}>
                <i className="fas fa-puzzle-piece" style={{ marginRight: 6 }} />Plug-in Slots (Per-Project — ADD files here when onboarding)
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[
                  { slot: 'Login Strategy', iface: 'BaseLoginStrategy.do_login()', file: 'login/{project}_login.py', color: '#ff85c0' },
                  { slot: 'Site Handler', iface: 'BaseSiteAdapter.dismiss_popups()', file: 'project_handlers/{project}_handler.py', color: '#ffc53d' },
                  { slot: 'UI Framework Selectors', iface: 'UI_FRAMEWORK_REGISTRY', file: 'ui_frameworks/{framework}.py', color: '#b37feb' },
                ].map((s) => (
                  <div key={s.slot} style={{ flex: 1, minWidth: 200, background: 'rgba(0,0,0,0.3)', borderRadius: 6, padding: '8px 10px', border: `1px solid ${s.color}33` }}>
                    <div style={{ fontSize: 11, fontWeight: 700, color: s.color }}>{s.slot}</div>
                    <div style={{ fontSize: 10, color: '#a0b8cc', marginTop: 2, fontFamily: 'monospace' }}>{s.iface}</div>
                    <div style={{ fontSize: 9, color: '#8c8c8c', marginTop: 4, fontFamily: 'monospace' }}>{s.file}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* Arrow */}
            <div style={{ textAlign: 'center', color: '#4a5568', fontSize: 16 }}>▼</div>

            {/* Layer 3: Concrete Plug-ins */}
            <div style={{ background: 'rgba(235,47,150,0.12)', border: '1px solid rgba(235,47,150,0.3)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#ff85c0', marginBottom: 8 }}>
                <i className="fas fa-cubes" style={{ marginRight: 6 }} />Concrete Plug-ins (Existing + Planned)
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {[
                  { proj: 'OneForma', domain: 'oneforma.com', ui: 'Element Plus', status: 'ACTIVE', color: '#69c0ff' },
                  { proj: 'Flow', domain: 'flow.centific.com', ui: 'Ant Design', status: 'ACTIVE', color: '#95de64' },
                  { proj: 'UPS', domain: 'ups.com', ui: 'Custom', status: 'PLANNED', color: '#ffa940' },
                  { proj: 'Intune', domain: 'intune.microsoft.com', ui: 'Microsoft UI', status: 'PLANNED', color: '#b37feb' },
                ].map((p) => (
                  <div key={p.proj} style={{ flex: 1, minWidth: 140, background: 'rgba(0,0,0,0.3)', borderRadius: 6, padding: '8px 10px', border: `1px ${p.status === 'PLANNED' ? 'dashed' : 'solid'} ${p.color}33` }}>
                    <div style={{ fontSize: 11, fontWeight: 700, color: p.color }}>{p.proj} <span style={{ fontSize: 8, background: `${p.color}22`, padding: '1px 4px', borderRadius: 3 }}>{p.status}</span></div>
                    <div style={{ fontSize: 9, color: '#8c8c8c', marginTop: 2 }}>{p.domain}</div>
                    <div style={{ fontSize: 9, color: '#a0b8cc', marginTop: 2 }}>UI: {p.ui}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* ── New Project Onboarding Flow ── */}
        <div style={{ padding: 16, background: '#f0f7ff', borderRadius: 8, border: '1px solid #d6e4ff', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#1890ff' }}>
            <i className="fas fa-route" style={{ marginRight: 8 }} />New Project Onboarding Flow (5 Steps)
          </h4>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'stretch' }}>
            {[
              { step: '1', title: 'Analyze Login Flow', desc: 'Identify UI framework, form fields, OTP/MFA, dashboard indicators', color: '#1890ff' },
              { step: '2', title: 'Add Login Strategy', desc: 'Create login/{project}_login.py implementing BaseLoginStrategy', color: '#52c41a' },
              { step: '3', title: 'Add Site Handler', desc: 'Create project_handlers/{project}_handler.py for popups/noise', color: '#fa8c16' },
              { step: '4', title: 'Register Routing', desc: 'Add hostname pattern to LoginRouter + SiteAdapter registry', color: '#722ed1' },
              { step: '5', title: 'UI Selectors (if new framework)', desc: 'Add selector group to UI_FRAMEWORK_REGISTRY', color: '#eb2f96' },
            ].map((s) => (
              <div key={s.step} style={{ flex: 1, minWidth: 140, padding: 10, background: '#fff', borderRadius: 6, border: `1px solid ${s.color}33`, display: 'flex', flexDirection: 'column' }}>
                <div style={{ fontSize: 18, fontWeight: 700, color: s.color, marginBottom: 4 }}>{s.step}</div>
                <div style={{ fontSize: 11, fontWeight: 600, color: '#333', marginBottom: 4 }}>{s.title}</div>
                <div style={{ fontSize: 10, color: '#666', lineHeight: 1.5, flex: 1 }}>{s.desc}</div>
              </div>
            ))}
          </div>
          <div style={{ marginTop: 12, padding: '8px 10px', background: '#f6ffed', borderRadius: 4, border: '1px solid #b7eb8f', fontSize: 11, color: '#389e0d', lineHeight: 1.6 }}>
            <strong>Zero-Touch Promise:</strong> Steps 1–5 do NOT modify any file in <code>Orchestrator/</code>, <code>nl_tools_registry.py</code>, <code>playwright_manager.py</code>, or <code>*_executor.py</code>. The core engine remains untouched.
          </div>
        </div>

        {/* ── NVR Rule Diagram ── */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, border: '1px solid #ffd591', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#fa8c16' }}>
            <i className="fas fa-compass" style={{ marginRight: 8 }} />NVR (Navigation Verification Rule) — Reusable Across All Projects
          </h4>
          <div style={{ fontFamily: 'monospace', fontSize: 10, background: '#0a1a2f', color: '#ffc53d', padding: 14, borderRadius: 6, lineHeight: 1.8, marginBottom: 10 }}>
{`click(el, wait_navigation=True)
  │
  ├─ 1. Click strategies: standard → force → JS dispatch
  │
  ├─ 2. NVR Check: page.wait_for_url(url != url_before, timeout=8000ms)
  │     ├─ URL changed → wait_for_load_state("networkidle", 5000ms) → return {ok, changed:true}
  │     └─ URL unchanged → enter hover-retry
  │
  ├─ 3. Hover-Retry (O5): el.hover() + sleep(0.3s) + el.click(force=True)
  │     └─ Re-check URL change (timeout=4000ms)
  │         ├─ Changed → return {ok, changed:true, retried:true}
  │         └─ Still unchanged → return {ok, changed:false}  ← WARNING state
  │
  └─ 4. C# Consumer:
        ├─ status="success" → step passed
        ├─ status="warning" (changed=false) → step passed+warning, retry skipped if URL already changed
        └─ status="failed" → retry (with O4 URL pre-check to avoid duplicate action)`}
          </div>
          <div style={{ fontSize: 11, color: '#8c8c8c', lineHeight: 1.6 }}>
            <strong>Why reusable:</strong> NVR operates on Playwright's <code>page.url</code> — it has zero knowledge of which project or UI framework is running. Any new project gets NVR for free.
          </div>
        </div>

        {/* ── audit_dom Dual Mode ── */}
        <div style={{ padding: 16, background: '#f9f0ff', borderRadius: 8, border: '1px solid #d3adf7', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#722ed1' }}>
            <i className="fas fa-search-plus" style={{ marginRight: 8 }} />audit_dom Dual Mode — Performance vs Forensics
          </h4>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 220, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #d3adf7' }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: '#722ed1', marginBottom: 6 }}>
                <i className="fas fa-bolt" style={{ marginRight: 4 }} />summary mode (default)
              </div>
              <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
                <div>• Payload: &lt;2KB</div>
                <div>• Captures: page.url, title, visible text snippets, error overlays</div>
                <div>• Use case: every step's lightweight diagnostic</div>
                <div>• Performance impact: negligible</div>
              </div>
            </div>
            <div style={{ flex: 1, minWidth: 220, padding: 12, background: '#fff', borderRadius: 6, border: '1px solid #ff7875' }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: '#f5222d', marginBottom: 6 }}>
                <i className="fas fa-bug" style={{ marginRight: 4 }} />full mode (failure-triggered)
              </div>
              <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
                <div>• Payload: ~50KB</div>
                <div>• Captures: cell outerHTML, full DOM tree, locator snapshots</div>
                <div>• Use case: auto-triggered by CaseExecutionOrchestrator on step failure</div>
                <div>• Performance impact: one-time cost, only on failure</div>
              </div>
            </div>
          </div>
        </div>

        {/* ── New Tech / New UI Framework Onboarding ── */}
        <div style={{ padding: 16, background: '#e6fffb', borderRadius: 8, border: '1px solid #87e8de', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#13c2c2' }}>
            <i className="fas fa-paint-brush" style={{ marginRight: 8 }} />New UI Framework Onboarding (e.g. Naive UI, Arco Design)
          </h4>
          <div style={{ fontFamily: 'monospace', fontSize: 10, background: '#0a1a2f', color: '#13c2c2', padding: 14, borderRadius: 6, lineHeight: 1.8, marginBottom: 10 }}>
{`ui_frameworks/
├── element_plus.py     ← .el-menu, .el-submenu__title, .el-select-dropdown
├── ant_design.py       ← .ant-menu, .ant-menu-submenu-title, .ant-select-dropdown
├── naive_ui.py         ← .n-menu, .n-submenu, .n-select-menu  [PLANNED]
└── arco_design.py      ← .arco-menu, .arco-submenu, .arco-select  [PLANNED]

UI_FRAMEWORK_REGISTRY = {
    "element-plus": ElementPlusSelectors,
    "ant-design":   AntDesignSelectors,
    "naive-ui":     NaiveUiSelectors,     # add 1 line
    "arco":         ArcoDesignSelectors,  # add 1 line
}`}
          </div>
          <div style={{ fontSize: 11, color: '#555', lineHeight: 1.6 }}>
            Executors resolve selectors via <code>UI_FRAMEWORK_REGISTRY[framework].submenu_title</code> — they never hardcode <code>.el-submenu__title</code>. Adding Naive UI = 1 new file + 1 registry line. All executors (Form/Table/Page) automatically support the new framework.
          </div>
        </div>

        {/* ── Extensibility Decision Matrix ── */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, border: '1px solid #ffa39e', marginBottom: 16 }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#f5222d' }}>
            <i className="fas fa-table" style={{ marginRight: 8 }} />Extensibility Decision Matrix — Where to Add Code
          </h4>
          <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#fff1f0' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Scenario</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Touch Core?</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Add Plug-in?</th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #ffa39e' }}>Files to Create/Modify</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ background: '#fff' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>New project (same UI framework)</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#f5222d', fontWeight: 600 }}>NO</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#52c41a', fontWeight: 600 }}>YES</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>login/<span style={{ color: '#1890ff' }}>&#123;proj&#125;</span>_login.py + project_handlers/<span style={{ color: '#1890ff' }}>&#123;proj&#125;</span>_handler.py + registry</td>
              </tr>
              <tr style={{ background: '#fafafa' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>New UI framework</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#f5222d', fontWeight: 600 }}>NO</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#52c41a', fontWeight: 600 }}>YES</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>ui_frameworks/<span style={{ color: '#1890ff' }}>&#123;fw&#125;</span>.py + 1 line in UI_FRAMEWORK_REGISTRY</td>
              </tr>
              <tr style={{ background: '#fff' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>New generic verb (e.g. drag_drop)</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#fa8c16', fontWeight: 600 }}>YES</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#8c8c8c' }}>N/A</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>nl_tools_registry.py (add tool) + C# OrchestratorMcpService (add method)</td>
              </tr>
              <tr style={{ background: '#fafafa' }}>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontWeight: 600 }}>New retry policy</td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#fa8c16', fontWeight: 600 }}>YES</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0' }}><span style={{ color: '#8c8c8c' }}>N/A</span></td>
                <td style={{ padding: '5px 8px', borderBottom: '1px solid #f0f0f0', fontFamily: 'monospace' }}>OrchestratorStepExecutor.cs (retry branch)</td>
              </tr>
            </tbody>
          </table>
        </div>

        {/* ── Key Design Principles ── */}
        <div style={{ padding: 16, background: '#fffbe6', borderRadius: 8, border: '1px solid #ffe58f' }}>
          <h4 style={{ margin: '0 0 12px 0', fontSize: 14, color: '#d48806' }}>
            <i className="fas fa-lightbulb" style={{ marginRight: 8 }} />Key Design Principles
          </h4>
          <ul style={{ fontSize: 12, color: '#4a5568', lineHeight: 2.0, paddingLeft: 20, margin: 0 }}>
            <li><strong>Stable Core, Volatile Periphery</strong> — Core engines (Orchestrator, MCP registry, PlaywrightManager, executors) are project-agnostic. All project-specifics live in plug-in files.</li>
            <li><strong>Semantic Locators over DOM Hierarchy</strong> — Executors use <code>context/column/row/label</code> semantics, never <code>locator("..").locator("input")</code> DOM chains. Survives page redesigns.</li>
            <li><strong>Discrete Assembly</strong> — Executors are CLI-like commands (click, fill, navigate). The LLM is the orchestrator that assembles them per run. No monolithic scripts.</li>
            <li><strong>NVR is a Cross-Cutting Concern</strong> — Navigation verification lives in <code>_click_with_spa_wait</code>, not in project handlers. Every project benefits automatically.</li>
            <li><strong>Failure Forensics Built-in</strong> — <code>audit_dom(full)</code> auto-triggers on failure, capturing DOM state for offline analysis. No project-specific instrumentation needed.</li>
            <li><strong>Idempotent Retries</strong> — C# retry logic checks URL state before re-issuing navigation (O4), preventing duplicate submissions from async navigation delays.</li>
          </ul>
        </div>
      </div>
    ),
  },
  {
    id: 'recorder-accuracy-locator',
    icon: 'fas fa-crosshairs',
    name: 'Recorder Accuracy & Semantic Locator',
    completed: 6,
    total: 6,
    overview: 'The Interactive Case Recorder must capture exactly what the user did — no more, no less. This feature covers the event-filtering pipeline that eliminates synthetic noise (page state restoration, dialog close focus drift, switch+checkbox duplicate clicks), and the semantic locator pipeline that carries recorded selectors directly into the execution layer as first-class semantic data (not fragile CSS selectors). All design decisions follow Playwright official recorder practices (isTrusted, change-pairs-with-input, WeakMap hover cache).',
    capabilities: [
      'isTrusted event filtering — drops synthetic events (page state restoration, dialog close focus drift) at the JS listener entry point',
      'Change pairs with input — text input/textarea change events must have a preceding trusted input event (filters HTMLElement.focus() synthetic changes)',
      'Switch + checkbox single-handler dedup — button[role="switch"] is the canonical action; inner checkbox click is dropped',
      'Tooltip hover cache (WeakMap) — pointerenter/focusin captures Radix/Tooltip content before mouseleave unmounts it; click reads from cache (decoupled from tooltip DOM lifecycle)',
      'Container anchor — walks up to 5 ancestors to find h1-h6 heading + card-like container, generates "div.rounded-lg.border:has(h3:has-text(\\"QA\\"))" selector for no-label controls',
      'recorded_locator → semantic_locator pipeline — recorded CSS/ordinal/depth_path/composite_key selectors are preserved as immutable record_intenthint and injected into execution via FastPath',
    ],
    architecture: 'JS Recorder (recording_manager.py) → isTrusted + change-pair + dedup filters → element features (incl. recorded_locator, container_anchor) → NLConverter (nl_converter.py) → record_intenthint JSON → ParseRecordedStepsFromMcpResponse → TestStep.RecordIntentHint → PreserveRecorderFieldsThroughStandardization (Plan A) + UpsertRecordedStepsToCapabilityLearnedAsync (Plan B) → FastPath L2241 injects recorded_locator into cached IntentHintJson → MCP page_template.py.tpl _locate_by_recorded_locator',
    specs: [],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* ── Section 1: isTrusted Event Filtering ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-shield-alt" style={{ marginRight: 4, color: '#52c41a' }} />① isTrusted Event Filtering — Drop Synthetic Noise
          </h4>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, marginBottom: 14 }}>
            Playwright official recorder uses <code style={{ color: '#ffc53d' }}>event.isTrusted</code> as the first gate. All synthetic events
            (page state restoration, Radix focus-trap, programmatic <code>.focus()</code> calls) have <code style={{ color: '#ff7875' }}>isTrusted=false</code>.
            The handler returns immediately — no time-window heuristics needed.
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 200, background: 'rgba(82,196,26,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(82,196,26,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#95de64', marginBottom: 6 }}>✓ User Real Action</div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                <code>isTrusted=true</code><br />
                • Mouse click, key press, paste<br />
                • Select dropdown change<br />
                • Text input typing<br />
                <span style={{ color: '#52c41a' }}>→ Recorded as step</span>
              </div>
            </div>
            <div style={{ flex: 1, minWidth: 200, background: 'rgba(245,34,45,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(245,34,45,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#ff7875', marginBottom: 6 }}>✗ Synthetic Event (Dropped)</div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
                <code>isTrusted=false</code><br />
                • Page load state restoration<br />
                • Radix focus-trap on dialog open<br />
                • HTMLElement.focus() programmatic<br />
                • Dialog close focus drift<br />
                <span style={{ color: '#f5222d' }}>→ return; (no step recorded)</span>
              </div>
            </div>
          </div>
          <div style={{ fontSize: 10, color: '#666', marginTop: 10, fontStyle: 'italic' }}>
            Implementation: every handler (click/input/change) first line — <code style={{ color: '#ffc53d' }}>if (!event.isTrusted) return;</code>
          </div>
        </div>

        {/* ── Section 2: Change Pairs with Input ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-link" style={{ marginRight: 4, color: '#1890ff' }} />② Change Pairs with Input — Filter <code>focus()</code> False Positives
          </h4>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, marginBottom: 14 }}>
            Edge case: <code>HTMLElement.focus()</code> produces <code style={{ color: '#ffc53d' }}>isTrusted=true</code> blur/change events.
            To distinguish real user typing from programmatic focus, the change handler requires a preceding trusted <code>input</code> event
            on the same element within the current focus session.
          </div>
          <div style={{ fontSize: 11, fontFamily: 'monospace', lineHeight: 1.8, color: '#a0b8cc', background: 'rgba(0,0,0,0.3)', padding: 12, borderRadius: 8 }}>
            <div style={{ color: '#69c0ff' }}>// Maintain last input element</div>
            <div>window.<span style={{ color: '#ffc53d' }}>__recorder_last_input_el</span> = null;</div>
            <div style={{ marginTop: 6 }}><span style={{ color: '#95de64' }}>input handler</span>: if (event.isTrusted) <span style={{ color: '#ffc53d' }}>__recorder_last_input_el</span> = el;</div>
            <div style={{ marginTop: 6 }}><span style={{ color: '#95de64' }}>change handler</span>:</div>
            <div>  if (!event.isTrusted) return;</div>
            <div>  if (tag === 'input' || tag === 'textarea') {'{'}</div>
            <div>    if (<span style={{ color: '#ffc53d' }}>__recorder_last_input_el</span> !== el) <span style={{ color: '#f5222d' }}>return; // drop — no preceding trusted input</span></div>
            <div>    <span style={{ color: '#ffc53d' }}>__recorder_last_input_el</span> = null; // consume</div>
            <div>  {'}'}</div>
          </div>
          <div style={{ fontSize: 10, color: '#666', marginTop: 10, fontStyle: 'italic' }}>
            Result: real user typing has trusted input → change passes. Programmatic focus triggers change without input → dropped.
          </div>
        </div>

        {/* ── Section 3: Switch + Checkbox Dedup ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-toggle-on" style={{ marginRight: 4, color: '#b37feb' }} />③ Switch + Checkbox Single-Handler Dedup
          </h4>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, marginBottom: 14 }}>
            shadcn Switch = <code>&lt;button role="switch"&gt;</code> wrapping <code>&lt;input type="checkbox"&gt;</code>. One user click fires
            two events (button click + inner checkbox click). The button click is the canonical action; the inner checkbox click is dropped.
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: 140, background: 'rgba(114,46,209,0.15)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(114,46,209,0.4)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#b37feb', marginBottom: 4 }}>Canonical Action</div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                <code>button[role="switch"]</code><br />
                → &quot;Toggle 'Active Status' switch&quot;<br />
                <span style={{ color: '#52c41a' }}>✓ Recorded</span>
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', color: '#4a5568', fontSize: 16 }}>≠</div>
            <div style={{ flex: 1, minWidth: 140, background: 'rgba(245,34,45,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(245,34,45,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#ff7875', marginBottom: 4 }}>Dropped Duplicate</div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                Inner <code>input[type="checkbox"]</code> click<br />
                → same user action, different element<br />
                <span style={{ color: '#f5222d' }}>✗ Dropped via closest('button[role="switch"]')</span>
              </div>
            </div>
          </div>
        </div>

        {/* ── Section 4: Tooltip Hover Cache ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-comment-dots" style={{ marginRight: 4, color: '#ffc53d' }} />④ Tooltip Hover Cache — Icon-Only Button Label Rescue
          </h4>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, marginBottom: 14 }}>
            shadcn/Radix Tooltip Content renders in a Portal at <code>document.body</code> and unmounts on <code>mouseleave</code>.
            When the user clicks an icon-only button, <code>mouseleave</code> fires before <code>click</code> — the tooltip is already gone.
            Result: all label sources empty, falls back to <code>icon_label='pencil'</code> → wrong step &quot;Click 'pencil' button&quot;.
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
            <div style={{ flex: 1, minWidth: 200, background: 'rgba(245,34,45,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(245,34,45,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#ff7875', marginBottom: 6 }}>✗ Before Fix</div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5, fontFamily: 'monospace' }}>
                mouseleave → tooltip unmount<br />
                click → aria-describedby=''<br />
                &nbsp;&nbsp;data_tooltip=''<br />
                &nbsp;&nbsp;title_attr=''<br />
                → fallback: icon_label='pencil'<br />
                → &quot;Click 'pencil' button&quot; <span style={{ color: '#f5222d' }}>✗</span>
              </div>
            </div>
            <div style={{ flex: 1, minWidth: 200, background: 'rgba(82,196,26,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(82,196,26,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#95de64', marginBottom: 6 }}>✓ After Fix (WeakMap Cache)</div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5, fontFamily: 'monospace' }}>
                pointerenter → wait 120ms<br />
                &nbsp;&nbsp;→ find [role="tooltip"]<br />
                &nbsp;&nbsp;→ verify aria-describedby<br />
                &nbsp;&nbsp;→ <span style={{ color: '#ffc53d' }}>cache.set(el, "Edit Multiplier")</span><br />
                click → getFeatures reads cache<br />
                → data_tooltip='Edit Multiplier'<br />
                → &quot;Click 'Edit Multiplier' button&quot; <span style={{ color: '#52c41a' }}>✓</span>
              </div>
            </div>
          </div>
          <div style={{ fontSize: 10, color: '#666', fontStyle: 'italic' }}>
            Key design: cache decouples tooltip text from click-time DOM state. Even 0ms mouseleave→click gap still has the cached label.
          </div>
        </div>

        {/* ── Section 5: Container Anchor ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-vector-square" style={{ marginRight: 4, color: '#13c2c2' }} />⑤ Container Anchor — Locate No-Label Controls
          </h4>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, marginBottom: 14 }}>
            shadcn Switch / icon-only button in a card have no accessible name. The recorder walks up to 5 ancestors to find an
            <code>h1-h6</code> heading + card-like container, then generates a Playwright <strong>Chained Locator</strong>:
            <code style={{ color: '#ffc53d' }}>div.rounded-lg.border:has(h3:has-text("QA"))</code>
          </div>
          <div style={{ fontSize: 11, fontFamily: 'monospace', lineHeight: 1.8, color: '#a0b8cc', background: 'rgba(0,0,0,0.3)', padding: 12, borderRadius: 8, marginBottom: 10 }}>
            <div style={{ color: '#69c0ff' }}>// Walk ancestor chain (3 sources per level)</div>
            <div>for (depth = 0; depth &lt; 6; depth++) {'{'}</div>
            <div>  <span style={{ color: '#95de64' }}>Source 1</span>: node itself is h1-h6 → use as heading</div>
            <div>  <span style={{ color: '#95de64' }}>Source 2</span>: descendant headings (card body wrapping h3)</div>
            <div>  <span style={{ color: '#95de64' }}>Source 3</span>: previous sibling headings (sibling card section)</div>
            <div>{'}'}</div>
            <div style={{ marginTop: 6, color: '#ffc53d' }}>// Output: container_anchor = {'{'} heading, heading_tag, card_class, card_selector {'}'}</div>
          </div>
          <div style={{ background: 'rgba(19,194,194,0.12)', border: '1px solid rgba(19,194,194,0.3)', borderRadius: 8, padding: '10px 12px' }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: '#13c2c2', marginBottom: 4 }}>Generated card_selector example</div>
            <div style={{ fontSize: 10, color: '#a0b8cc', fontFamily: 'monospace' }}>
              div.rounded-lg.border:has(h3:has-text("QA"))
            </div>
            <div style={{ fontSize: 10, color: '#666', marginTop: 4 }}>
              → Used by <code>_locate_in_card()</code> in page_template.py.tpl to find no-label switch/button inside the card
            </div>
          </div>
        </div>

        {/* ── Section 6: Recorded Locator → Semantic Locator Pipeline ── */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-project-diagram" style={{ marginRight: 4, color: '#fa8c16' }} />⑥ Recorded Locator → Semantic Locator Pipeline
          </h4>
          <div style={{ fontSize: 11, color: '#a0b8cc', lineHeight: 1.7, marginBottom: 14 }}>
            Recorded selectors (CSS / ordinal / depth_path / composite_key) are NOT treated as fragile CSS to be replayed blindly.
            They are promoted to first-class <strong>semantic data</strong> — preserved as <code style={{ color: '#ffc53d' }}>record_intenthint</code>
            (immutable recorder output) and injected into the execution layer via FastPath, where <code>_locate_by_recorded_locator</code>
            uses them as the highest-priority strategy before falling back to label/aria/anchor-based heuristics.
          </div>

          {/* Two distinct intent_hint fields */}
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
            <div style={{ flex: 1, minWidth: 200, background: 'rgba(82,196,26,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(82,196,26,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#95de64', marginBottom: 4 }}>intent_hint <span style={{ color: '#666', fontWeight: 400 }}>(camelCase)</span></div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                Standardized LLM output<br />
                <strong>Mutable</strong> — regenerated by Dify standardization<br />
                Used by FastPath after value merge
              </div>
            </div>
            <div style={{ flex: 1, minWidth: 200, background: 'rgba(250,140,22,0.12)', borderRadius: 8, padding: '10px 12px', border: '1px solid rgba(250,140,22,0.3)' }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: '#ffc53d', marginBottom: 4 }}>record_intenthint <span style={{ color: '#666', fontWeight: 400 }}>(snake_case)</span></div>
              <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.5 }}>
                Recorder output (recorded_locator + container_anchor)<br />
                <strong>Immutable</strong> — preserved through standardization<br />
                Cleared only when step text is modified by user
              </div>
            </div>
          </div>

          {/* End-to-end pipeline diagram */}
          <div style={{ fontSize: 11, fontFamily: 'monospace', lineHeight: 2, color: '#a0b8cc', background: 'rgba(0,0,0,0.3)', padding: 14, borderRadius: 8 }}>
            <div style={{ color: '#69c0ff', fontWeight: 600, marginBottom: 8 }}>End-to-End Pipeline</div>
            <div>① <span style={{ color: '#95de64' }}>JS Recorder</span> — captures features (recorded_locator, container_anchor, tooltip cache)</div>
            <div>↓</div>
            <div>② <span style={{ color: '#69c0ff' }}>NLConverter</span> — writes record_intenthint JSON (immutable recorder data)</div>
            <div>↓</div>
            <div>③ <span style={{ color: '#ffc53d' }}>ParseRecordedStepsFromMcpResponse</span> — reads both 'intent_hint' and 'record_intenthint'</div>
            <div>↓</div>
            <div>④ <span style={{ color: '#b37feb' }}>PreExec_StandardizeSteps (Dify)</span> — standardizes intent_hint, may drop record_intenthint</div>
            <div>↓</div>
            <div>⑤ <span style={{ color: '#13c2c2' }}>PreserveRecorderFieldsThroughStandardization</span> (Plan A) — restores record_intenthint from backup</div>
            <div>&nbsp;&nbsp;&nbsp;<span style={{ color: '#666' }}>+ UpsertRecordedStepsToCapabilityLearnedAsync</span> (Plan B) — sediments to CapabilityLearned (Source="recorded", Confidence=0.5)</div>
            <div>↓</div>
            <div>⑥ <span style={{ color: '#fa8c16' }}>FastPath L2241</span> — extracts recorded_locator from record_intenthint, injects into cached IntentHintJson</div>
            <div>↓</div>
            <div>⑦ <span style={{ color: '#ff85c0' }}>MCP page_template.py.tpl</span> — <code>_locate_by_recorded_locator</code> (highest priority) → fallback to label/aria/anchor</div>
          </div>

          {/* Locator strategies table */}
          <div style={{ background: 'rgba(250,140,22,0.08)', border: '1px solid rgba(250,140,22,0.3)', borderRadius: 8, padding: '12px 16px', marginTop: 14 }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#ffc53d', marginBottom: 8 }}>
              <i className="fas fa-list-ol" style={{ marginRight: 6 }} />_locate_by_recorded_locator Strategy Chain (Priority Order)
            </div>
            <table style={{ width: '100%', fontSize: 11, borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid rgba(250,140,22,0.3)' }}>
                  <th style={{ padding: '6px 8px', textAlign: 'left', color: '#ffc53d' }}>Priority</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', color: '#ffc53d' }}>Strategy</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', color: '#ffc53d' }}>Source</th>
                  <th style={{ padding: '6px 8px', textAlign: 'left', color: '#ffc53d' }}>Use Case</th>
                </tr>
              </thead>
              <tbody>
                <tr><td style={{ padding: '5px 8px', color: '#95de64' }}>1</td><td style={{ padding: '5px 8px' }}><code>css_selector</code></td><td style={{ padding: '5px 8px' }}>recorded_locator</td><td style={{ padding: '5px 8px' }}>Stable CSS (id, data-testid)</td></tr>
                <tr><td style={{ padding: '5px 8px', color: '#95de64' }}>2</td><td style={{ padding: '5px 8px' }}><code>role_selector</code></td><td style={{ padding: '5px 8px' }}>recorded_locator</td><td style={{ padding: '5px 8px' }}>Playwright role=button[name="..."]</td></tr>
                <tr><td style={{ padding: '5px 8px', color: '#69c0ff' }}>3</td><td style={{ padding: '5px 8px' }}><code>ordinal_index</code></td><td style={{ padding: '5px 8px' }}>recorded_locator</td><td style={{ padding: '5px 8px' }}>Nth button in container (fallback)</td></tr>
                <tr><td style={{ padding: '5px 8px', color: '#69c0ff' }}>4</td><td style={{ padding: '5px 8px' }}><code>depth_path</code></td><td style={{ padding: '5px 8px' }}>recorded_locator</td><td style={{ padding: '5px 8px' }}>DOM path main&gt;div:nth-child(2)&gt;button</td></tr>
                <tr><td style={{ padding: '5px 8px', color: '#b37feb' }}>5</td><td style={{ padding: '5px 8px' }}><code>container_anchor</code></td><td style={{ padding: '5px 8px' }}>record_intenthint</td><td style={{ padding: '5px 8px' }}>Chained Locator: card:has(heading) child</td></tr>
                <tr><td style={{ padding: '5px 8px', color: '#b37feb' }}>6</td><td style={{ padding: '5px 8px' }}><code>label/aria</code></td><td style={{ padding: '5px 8px' }}>intent_hint</td><td style={{ padding: '5px 8px' }}>Traditional label-based fallback</td></tr>
              </tbody>
            </table>
          </div>

          {/* Plan A + B note */}
          <div style={{ background: 'rgba(114,46,209,0.12)', border: '1px solid rgba(114,46,209,0.3)', borderRadius: 8, padding: '10px 12px', marginTop: 12 }}>
            <div style={{ fontSize: 11, fontWeight: 600, color: '#b37feb', marginBottom: 4 }}>
              <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />Dual-Path Preservation (Plan A + Plan B)
            </div>
            <div style={{ fontSize: 10, color: '#a0b8cc', lineHeight: 1.6 }}>
              <strong style={{ color: '#b37feb' }}>Plan A</strong>: <code>PreserveRecorderFieldsThroughStandardization</code> — restores record_intenthint from backup after Dify standardization (handles Run From Start mode)<br />
              <strong style={{ color: '#b37feb' }}>Plan B</strong>: <code>UpsertRecordedStepsToCapabilityLearnedAsync</code> — sediments each recorded step to CapabilityLearned (Source="recorded", Confidence=0.5) so FastPath can hit on next run even if record_intenthint is lost
            </div>
          </div>
        </div>
      </div>
    ),
  },

  // ═══════════════════════════════════════════════════════════════════════════
  // V6 ARCHITECTURE (added 2026-07-20)
  // 9 surgical cuts for stability. See full spec: .trae/specs/platform-stability-and-schema-contracts/MCPPlaywright-Platform-Stability-v6-Spec.md
  // ═══════════════════════════════════════════════════════════════════════════
  {
    id: 'v6-architecture',
    icon: 'fas fa-shield-halved',
    name: 'V6 — 9 Surgical Cuts for Stability',
    completed: 9,
    total: 9,
    overview:
      'V6 fixes "fragile + slow" via 9 independently-deployable phases (P0-P9). Each phase is a surgical cut addressing one specific pain point. V6 does NOT introduce new architecture (V7 does). RunFromStart MUST NOT fail at any phase. All phases now passing — closed-loop verified.',
    capabilities: [
      'P0: 12-step centrifuge E2E integration baseline — measurable stability baseline',
      'P1: IntentHint Schema Contract — Pydantic extra="forbid" + C# IntentHintRecord.Validate mirror + delete ~20 schema-drift P-Fix patches',
      'P2: post-step side effects moved to Task.Run — 11 user-invisible DB writes async, saves 3-6s/step',
      'P3: Verify path via schema — verify steps skip LLM routing, consume VerifyAssertion directly, 19-26s → ≤3s',
      'P4: Removed Task.Delay(2000) on P1Verify gate retry — 2s saved per verify retry',
      'P5: TemplateHash column — CapabilityLearned cache detects template changes, kills stale cache interference',
      'P6: Template cleanup — deleted 39 print() + 5 logger.debug() + 30 duplicate helper definitions; fixed _modal_is_open defined twice (real bug)',
      'P7: Auto-generated helper_manifest.json — 223 helpers, 62 duplicates, 4 dead code, regenerated on every MCP startup',
      'P8: Test impact map — test_impact_map.json: 21 templates × 53 four_tuples → case_ids. Answers "which cases to regression-test when helper X changes"',
      'P9: Helper Manifest visualization page — HelperManifest.tsx at /helper-manifest route (Docs dropdown entry)',
    ],
    architecture:
      'V6 is NOT a new architecture layer. It is 9 surgical cuts on existing architecture. Composition: P0 (baseline) → P1 (schema) → P2/P3 (parallel) → P5 (depends P1) → P4 → P6 (cleanup, parallel) → P7 → P8 → P9. Each phase independently rollback-safe.',
    specs: [
      { name: 'MCPPlaywright-Platform-Stability-v6-Spec.md' },
      { name: 'checklist.md' },
      { name: 'helper-manifest-mockup.html' },
    ],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* V6 Phase Pipeline */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-project-diagram" style={{ marginRight: 4 }} />V6 Phase Execution Pipeline
          </h4>
          <div style={{ fontSize: 11, lineHeight: 1.8, fontFamily: 'Consolas, monospace' }}>
            <div style={{ color: '#52c41a' }}>P0 Integration Test Baseline ───┐</div>
            <div style={{ color: '#52c41a' }}>    (BUILD FIRST — no safety without baseline) │</div>
            <div style={{ color: '#1890ff' }}>    ↓                                 │</div>
            <div style={{ color: '#1890ff' }}>P1 IntentHint Schema Contract ────┐</div>
            <div style={{ color: '#1890ff' }}>    │                               │ (parallel)</div>
            <div style={{ color: '#1890ff' }}>    ↓                               ↓</div>
            <div style={{ color: '#722ed1' }}>P3 Verify via Schema     P2 post-step Task.Run</div>
            <div style={{ color: '#722ed1' }}>    │                               │</div>
            <div style={{ color: '#722ed1' }}>    ↓                               ↓</div>
            <div style={{ color: '#fa8c16' }}>    └─────────→ P5 TemplateHash ←─────┘</div>
            <div style={{ color: '#fa8c16' }}>                    │</div>
            <div style={{ color: '#fa8c16' }}>                    ↓</div>
            <div style={{ color: '#fa541c' }}>            P4 Remove Task.Delay(2000)</div>
            <div style={{ color: '#fa541c' }}>                    │</div>
            <div style={{ color: '#fa541c' }}>                    ↓</div>
            <div style={{ color: '#13c2c2' }}>            P6 Template Cleanup (pure cleanup, parallel)</div>
            <div style={{ color: '#13c2c2' }}>                    │</div>
            <div style={{ color: '#13c2c2' }}>                    ↓</div>
            <div style={{ color: '#eb2f96' }}>            P7 Helper Manifest → P8 Test Impact Map → P9 Visualization</div>
          </div>
        </div>

        {/* Design Principles */}
        <div style={{ padding: 16, background: '#f0f5ff', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #0066ff' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#0066ff' }}>
            <i className="fas fa-lightbulb" style={{ marginRight: 6 }} />Design Principles
          </h5>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>Defense-first</strong>: V6 introduces no new architecture. Surgical cuts only.</li>
            <li><strong>Reject over-engineering</strong>: C# mirror code (rejected — 80% internal logic changes give false confidence), BackgroundTaskQueue (rejected — no ordering requirement) explicitly rejected with documented rationale.</li>
            <li><strong>Pain-point driven</strong>: Every phase corresponds to a specific user pain quote.</li>
            <li><strong>Data + benchmark grounded</strong>: Every phase has baseline + benchmark, no subjective "is it faster".</li>
          </ul>
        </div>

        {/* Real-World Breakpoints */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #d48806' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#d48806' }}>
            <i className="fas fa-bug" style={{ marginRight: 6 }} />Real-World Breakpoints Discovered During V6 Execution
          </h5>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            V6 stability work uncovered 9 production breakpoints. Full details in <strong>Docs → Troubleshoot SOP → Known Breakpoints</strong>.
          </p>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fffbe6', borderBottom: '1px solid #d48806' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>#</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Breakpoint</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Status</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B1</strong></td><td style={{ padding: 4 }}>CapabilityGap project field inconsistency</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B2</strong></td><td style={{ padding: 4 }}>strict mode retry bypasses HealRouter</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B3</strong></td><td style={{ padding: 4 }}>cascaded_failure does not trigger early-fail</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B4</strong></td><td style={{ padding: 4 }}>AutoLockHealedStepsAsync dead code</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B5</strong></td><td style={{ padding: 4 }}>ClosedLoopService does not handle Recording status</td><td style={{ padding: 4, color: '#d48806', fontWeight: 600 }}>PENDING</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B6</strong></td><td style={{ padding: 4 }}>L1VerdictEngine misclassifies Create button as MODAL_TRIGGER</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B7</strong></td><td style={{ padding: 4 }}>radix-ui / shadcn-dialog modal detection failure</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B8</strong></td><td style={{ padding: 4 }}>CapabilityLearnedEntity missing TemplateHash column</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>B9</strong></td><td style={{ padding: 4 }}>AutoJob slow SQL — SELECT * loading 1MB+ Base64</td><td style={{ padding: 4, color: '#00a63e', fontWeight: 600 }}>FIXED</td></tr>
            </tbody>
          </table>
        </div>

        {/* B7 Case Study */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #52c41a' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#389e0d' }}>
            <i className="fas fa-search" style={{ marginRight: 6 }} />Case Study: B7 radix-ui / shadcn-dialog Detection
          </h5>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Symptom</strong>: centrifuge_pricing Step 7 "Click the 'Create' button" failed with <code>MODAL_NOT_OPENED</code>. All HealSignal logs showed <code>HasModal=False(btns=0)</code>.
          </p>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Root Cause</strong>: centrifuge_pricing uses radix-ui Dialog (shadcn-dialog), NOT Ant Design. Original 3 selectors missed it — radix-ui Dialog lacks <code>aria-modal="true"</code> (only <code>data-state="open"</code>).
          </p>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Fix</strong>: Added 4 new selectors in <code>side_effect_detector.py</code> L47-52:
          </p>
          <pre style={{ background: '#f5f5f5', padding: 8, borderRadius: 4, fontSize: 11, overflow: 'auto', margin: '0 0 8px 0' }}>
{`// radix-ui / shadcn-dialog
try { modal_count += countVisible('[data-radix-dialog-content]'); } catch(e) {}
try { modal_count += countVisible('[role="dialog"][data-state="open"]'); } catch(e) {}
try { modal_count += countVisible('.shadcn-dialog:not([hidden]):not([style*="display: none"])'); } catch(e) {}
// vaul-drawer
try { modal_count += countVisible('[vaul-drawer]'); } catch(e) {}`}
          </pre>
          <p style={{ fontSize: 12, color: '#4a5568', margin: 0 }}>
            <strong>Lesson</strong>: When L1 verify reports <code>modal_appeared=False</code> but user confirms modal is visible, ALWAYS check the project's UI library. Detector now covers Ant Design / Element UI / W3C / radix-ui / shadcn / vaul — if a new project uses a different library, add its selector.
          </p>
        </div>

        {/* B9 Case Study */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #52c41a' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#389e0d' }}>
            <i className="fas fa-search" style={{ marginRight: 6 }} />Case Study: B9 AutoJob Slow SQL
          </h5>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Symptom</strong>: AutoJob queries against TestCaseRunHistoryEntity took 18+ seconds on Azure SQL, exhausting ADO.NET connection pool, blocking case scheduling.
          </p>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Root Cause</strong>: <code>PostTestCaseToAIAgentJob.cs</code> called <code>GetList(param)</code> — a SELECT * loading three large Base64 fields: <code>ActualResult</code> (1MB+), <code>TestStepComplete</code> (500KB+), <code>IssueSummary</code>. List/concurrency queries never read these fields but always loaded them.
          </p>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Fix</strong>: New lightweight projection method <code>GetRunningLightListByProjectAsync</code> with <code>.Select()</code> projection excluding big Base64 fields. Three call sites updated (PostTestCaseToAIAgentJob L154 + L215, StartupConsistencyCheckService L22).
          </p>
          <p style={{ fontSize: 12, color: '#4a5568', margin: 0 }}>
            <strong>Result</strong>: Azure SQL query time 18s+ → &lt;500ms. ADO.NET connection pool freed. AutoJob scheduling latency back to sub-second.
          </p>
        </div>

        {/* Where to See V6 in Action */}
        <div style={{ padding: 16, background: '#f9f0ff', borderRadius: 8, borderLeft: '4px solid #722ed1' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#722ed1' }}>
            <i className="fas fa-eye" style={{ marginRight: 6 }} />Where to See V6 in Action
          </h5>
          <ol style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>Helper Manifest visualization (V6 P9)</strong>: Top nav <code>Docs → Helper Manifest</code> or URL <code>/helper-manifest</code>.</li>
            <li><strong>Helper Manifest JSON (V6 P7)</strong>: <code>CN_Digital_AITesting_MCPPlaywrightCMP/helper_manifest.json</code> — auto-generated on every MCP startup.</li>
            <li><strong>Test Impact Map JSON (V6 P8)</strong>: <code>CN_Digital_AITesting_MCPPlaywrightCMP/test_impact_map.json</code> — auto-generated.</li>
            <li><strong>Full breakpoint details</strong>: Top nav <code>Docs → Troubleshoot SOP → Known Breakpoints</code> tab.</li>
            <li><strong>V6/V7 architecture overview</strong>: Top nav <code>Docs → HowItWorks → V6/V7 Evolution</code> tab.</li>
          </ol>
        </div>
      </div>
    ),
  },

  // ═══════════════════════════════════════════════════════════════════════════
  // V7 OUTLOOK (added 2026-07-20)
  // Cross-project reuse layer. V7 spec written to §10.9. NOT yet started.
  // ═══════════════════════════════════════════════════════════════════════════
  {
    id: 'v7-outlook',
    icon: 'fas fa-recycle',
    name: 'V7 — Cross-Project Reuse Outlook',
    completed: 0,
    total: 7,
    overview:
      'V7 introduces a three-tier composition architecture: shared library + project layer + runtime layer. Goal: new project onboarding drops from "100% self-written" to "80% shared + 20% project-specific", cutting debug cycles from 5-10 to 1-3 per case. V7 spec written to §10.9. v7-OpenSpec.md NOT yet started. Per user constraint: "cross-project reuse as a separate V7 phase".',
    capabilities: [
      'Tier 1 Shared Library: shared_actions/ (login, form_submit, table_filter, modal_confirm, menu_navigate, verify_common)',
      'Tier 1 Shared Library: shared_packs/ (ant_design_pack, element_plus_pack, shadcn_pack, native_pack) — UI-library-specific selectors',
      'Tier 1 Shared Library: shared_ui_helpers.py.tpl (consolidated in V6 P6) + shared_constants.yaml',
      'Tier 2 Project Layer: probe.yaml + recording.gen.yaml + page_template.py.tpl (project-specific overrides ONLY) + CapabilityLearned (DB)',
      'Tier 3 Runtime Layer: L0 → L1 → L2 → ... → L8 fallback chain (V6 cleaned up, not redesigned)',
      'Composition rule: deep_merge(shared_pack > shared_actions > project_probe > project_recording)',
      'New project onboarding: classify UI library → import shared_pack → import shared_actions → write project probe → record cases → 80% pass on first try',
    ],
    architecture:
      'Three-Tier Composite. Shared library provides defaults. Project layer overrides project-specific behavior. Deep-merge preserves three-tier priority (existing V6 feature).',
    specs: [
      { name: 'MCPPlaywright-Platform-Stability-v6-Spec.md §10 (v7 Outlook)' },
    ],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* Three-Tier Architecture */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-layer-group" style={{ marginRight: 4 }} />V7 Three-Tier Architecture
          </h4>
          <pre style={{ background: 'transparent', padding: 0, color: '#52c41a', fontSize: 11, lineHeight: 1.8, overflow: 'auto', margin: 0 }}>
{`Tier 1: Shared Library (NEW in V7)
  ├─ shared_actions/                (login, form_submit, table_filter,
  │                                  modal_confirm, menu_navigate, verify_common)
  ├─ shared_ui_helpers.py.tpl       (canonical helpers, V6 P6 consolidated)
  ├─ shared_constants.yaml          (_FORCE_DISMISS_PATTERNS, _ICON_ALIASES)
  └─ shared_packs/                  (UI-library bundles)
      ├─ ant_design_pack.yaml       (Ant Design selectors — oneforma)
      ├─ element_plus_pack.yaml     (Element Plus selectors)
      ├─ shadcn_pack.yaml           (shadcn/ui selectors — centrifuge_pricing)
      └─ native_pack.yaml           (native HTML selectors)

Tier 2: Project Layer (CURRENT — preserved, not broken)
  ├─ probe.yaml                    (project DOM probe)
  ├─ recording.gen.yaml            (project business recording)
  ├─ page_template.py.tpl          (project-specific action overrides ONLY)
  └─ CapabilityLearned (DB)        (project-specific sediment)

Tier 3: Runtime Layer (CURRENT — preserved)
  └─ L0 → L1 → L2 → ... → L8 fallback chain (V6 cleaned up)`}
          </pre>
        </div>

        {/* V7 Depends on V6 */}
        <div style={{ padding: 16, background: '#f0f5ff', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #0066ff' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#0066ff' }}>
            <i className="fas fa-link" style={{ marginRight: 6 }} />V7 Depends on V6 Phase Completion
          </h5>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#e6f7ff', borderBottom: '1px solid #0066ff' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>V7 Capability</th>
                <th style={{ padding: 6, textAlign: 'left' }}>V6 Prerequisite</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>shared_actions with strict shape</td><td style={{ padding: 4 }}>P1 IntentHint Schema Contract</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>shared_ui_helpers single canonical</td><td style={{ padding: 4 }}>P6 Template Cleanup (13 duplicates → 1)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Cross-project change impact analysis</td><td style={{ padding: 4 }}>P7 Helper Manifest + P8 Test Impact Map</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Team-facing knowledge panel</td><td style={{ padding: 4 }}>P9 Visualization Page</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Safe FastPath invalidation on shared change</td><td style={{ padding: 4 }}>P5 TemplateHash</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>LockedScript double-lock stability</td><td style={{ padding: 4 }}>V6 stability baseline (P0-P9 all passing)</td></tr>
            </tbody>
          </table>
        </div>

        {/* Why V7 is Separate */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #d48806' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#d48806' }}>
            <i className="fas fa-bullseye" style={{ marginRight: 6 }} />Why V7 is Separate (not merged into V6)
          </h5>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>V6 is stability</strong>: V6 fixes "fragile + slow" via 9 surgical cuts. Mixing V7 scope risks destabilizing V6.</li>
            <li><strong>V6 unblocks V7</strong>: P1 makes shared actions possible. P6 consolidates shared helpers. P7+P8 provide change impact analysis. P5 makes FastPath safe.</li>
            <li><strong>V7 is architecture</strong>: V7 introduces new "shared_actions" layer. V6 explicitly avoids new architecture.</li>
            <li><strong>Scope discipline</strong>: User's hard-won lesson — "no OpenSpec, no review, no cutting." V7 needs its own OpenSpec review.</li>
          </ul>
        </div>

        {/* Reject C# mirror code */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #f5222d' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#f5222d' }}>
            <i className="fas fa-times-circle" style={{ marginRight: 6 }} />Rejected: C# Mirror Code (Why V7 Uses Test Impact Map Instead)
          </h5>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            User initially hypothesized "C# mirror code that changes with templates but doesn't execute". Analysis showed this is technically unviable:
          </p>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fff1f0', borderBottom: '1px solid #f5222d' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>Scenario</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Mirror Coverage</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Why</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Helper signature change</td><td style={{ padding: 4, color: '#00a63e' }}>~15% ✅</td><td style={{ padding: 4 }}>C# compile fails, immediately visible</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Helper rename/delete</td><td style={{ padding: 4, color: '#00a63e' }}>~5% ✅</td><td style={{ padding: 4 }}>C# can't find definition</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>Helper internal logic change</strong></td><td style={{ padding: 4, color: '#f5222d', fontWeight: 600 }}>~80% ❌</td><td style={{ padding: 4 }}>Signature unchanged → C# compiles → false confidence. User thinks "safe", 30/80 projects fail.</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>sample_code string changes</td><td style={{ padding: 4, color: '#f5222d' }}>❌</td><td style={{ padding: 4 }}>C# treats sample_code as Base64 blob, doesn't parse</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Python dynamic features (**kwargs)</td><td style={{ padding: 4, color: '#f5222d' }}>❌</td><td style={{ padding: 4 }}>Would need Dictionary&lt;string,object&gt; → maintenance explosion</td></tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Conclusion</strong>: C# mirror gives false confidence. Use test impact map (V6 P8) — when helper changes, run affected test cases. Test execution is the only ground truth.
          </p>
        </div>

        {/* Current Status */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, borderLeft: '4px solid #52c41a' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#389e0d' }}>
            <i className="fas fa-info-circle" style={{ marginRight: 6 }} />Current Status
          </h5>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li>✅ V7 spec written to §10.9 in <code>MCPPlaywright-Platform-Stability-v6-Spec.md</code></li>
            <li>❌ <code>shared_actions/</code> directory NOT created</li>
            <li>❌ <code>shared_packs/</code> directory NOT created</li>
            <li>❌ <code>v7-OpenSpec.md</code> NOT started</li>
            <li>❌ <code>config_loader.py</code> deep-merge 4-tier NOT extended</li>
            <li>⏸️ Per user constraint: "cross-project reuse as a separate V7 phase"</li>
            <li>⏸️ Triggers for V7 start: V6 P0-P9 all passing + user explicit approval</li>
          </ul>
        </div>
      </div>
    ),
  },
  {
    id: 'v8-shared-helpers',
    icon: 'fas fa-cubes',
    name: 'V8 — Shared Helpers Dedup & Seamless Wiring',
    completed: 3,
    total: 3,
    overview:
      'V8 lifts byte-identical helpers from project page_template.py.tpl files into shared_ui_helpers.py.tpl. The challenge: "extract to shared" is notoriously lossy — a missed call site silently becomes NameError at runtime. V8 solves this with a 4-layer closed-loop wiring (Load → Splice → Override → Verify) so that no helper call ever silently disappears. Verified end-to-end on centrifuge_pricing: _wait_for_toggle_state_change lifted to shared, local definition deleted, Step 5 state_changed verify still executes the 5s Playwright auto-wait correctly.',
    capabilities: [
      'Layer 1 Load: shared_ui_helpers.py.tpl read into _SHARED_HELPERS_STR at module import (template_base.py L97-100). Read once, cached in module global, zero per-build IO.',
      'Layer 2 Splice: ExecutorBase.build() prepends _SHARED_HELPERS_STR to FINAL sample_code BEFORE HEADER_BASE. Project template splices AFTER shared → Python late-binding lets project OVERRIDDEN same-name function win.',
      'Layer 3 Override: Project template can define same-name function with `# OVERRIDDEN` marker → local version replaces shared version (Python "last definition wins" rule). Call sites in project template still work because Python resolves names at call time, not at definition time.',
      'Layer 4 Verify: helper_manifest.py scans shared + all project templates, detects orphan/duplicate. _register_template_hash() mixes shared hash into combined hash → FastPath uses combined hash to invalidate stale cached capabilities.',
      'Closed loop: helper deleted from project template → shared version still callable (Python late-binding resolves to shared) → no NameError. Helper added to project template with same name → project version wins (Python "last definition wins").',
    ],
    architecture:
      '4-Layer Seamless Wiring: Load (module import) → Splice (prepend before HEADER_BASE) → Override (Python late-binding "last definition wins") → Verify (manifest scan + template hash). The splice order guarantees shared helpers are always defined BEFORE any project call site is reached at runtime.',
    specs: [
      { name: 'MCPPlaywright-Platform-Stability-v6-Spec.md §11 (V8 Shared Helpers Dedup)' },
      { name: 'Git commit 275c8d1 — v8 phase 3 (centrifuge_pricing/flow/intune/oneforma/ups)' },
    ],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* 4-Layer Wiring Diagram */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-layer-group" style={{ marginRight: 4 }} />V8 4-Layer Seamless Wiring
          </h4>
          <pre style={{ background: 'transparent', padding: 0, color: '#52c41a', fontSize: 11, lineHeight: 1.8, overflow: 'auto', margin: 0 }}>
{`ExecutorBase.build() produces FINAL sample_code:

┌──────────────────────────────────────────────────────────┐
│ Layer 1: _SHARED_HELPERS_STR  ← prepended FIRST           │
│   (loaded ONCE at module import via Path.read_text)       │
│                                                          │
│   async def _wait_for_toggle_state_change(locator, ...):  │
│       ... Playwright expect().to_have_attribute(...)      │
│                                                          │
│   async def _capture_element_state(locator): ...          │
│   async def _locate_button_in_row(...): ...              │
│   async def _normalize_icon_name(raw): ...               │
│                                                          │
├──────────────────────────────────────────────────────────┤
│ Layer 2: HEADER_BASE + SAMPLE_TEMPLATE (project)         │
│   (spliced AFTER shared → Python late-binding rules)      │
│                                                          │
│   # OVERRIDDEN (P3-Cluster6 v8): richer local version    │
│   async def _capture_element_state(locator): ...         │
│       ← overrides shared version (last def wins)         │
│                                                          │
│   # P3-Cluster6 (v8): _wait_for_toggle_state_change      │
│   # lifted to shared_ui_helpers.py.tpl                   │
│   ← NO local definition → calls resolve to shared version │
│                                                          │
│   ... await _wait_for_toggle_state_change(_sw_el, ...)   │
│       ← call site preserved → Python resolves at runtime │
├──────────────────────────────────────────────────────────┤
│ Layer 4: helper_manifest.py scans all helpers            │
│   - shared_ui_helpers.py.tpl → "shared_ui_helpers"        │
│   - centrifuge_pricing/templates/*.py.tpl → project key  │
│   - detects orphan (defined but not called)              │
│   - detects duplicate (defined in 2+ files without        │
│     # OVERRIDDEN marker)                                  │
│                                                          │
│   _register_template_hash() mixes shared hash into        │
│   combined hash → FastPath uses combined hash to          │
│   invalidate stale cached capabilities on shared change    │
└──────────────────────────────────────────────────────────┘`}
          </pre>
        </div>

        {/* Worked Example: centrifuge_pricing _wait_for_toggle_state_change */}
        <div style={{ padding: 16, background: '#f0f5ff', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #0066ff' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#0066ff' }}>
            <i className="fas fa-bug" style={{ marginRight: 6 }} />Worked Example: centrifuge_pricing Step 5 state_changed
          </h5>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            Symptom: Step 5 "Verify the toggle status changes" failed with <code>before=&apos;true&apos;, after=&apos;true&apos;</code> (STATE_NOT_CHANGED).
            User suspicion: "V8 lift _wait_for_toggle_state_change to shared broke the call site."
          </p>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            <strong>Investigation</strong> (evidence-driven, not speculation):
          </p>
          <ol style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><code>git diff 0743426..275c8d1</code> confirmed: v8 commit deleted local <code>_wait_for_toggle_state_change</code> definition, replaced with lift comment.</li>
            <li>grep <code>_wait_for_toggle_state_change</code> in page_template.py.tpl L666-669: call site <code>await _wait_for_toggle_state_change(_sw_el, _before_snapshot, timeout_ms=5000)</code> preserved.</li>
            <li>shared_ui_helpers.py.tpl L3223-3295: shared definition complete with <code>_pw_expect(locator).to_have_attribute(&quot;aria-checked&quot;, _expected, ...)</code>.</li>
            <li>template_base.py L97-100: <code>_SHARED_HELPERS_STR = _SHARED_HELPERS_PATH.read_text(encoding=&quot;utf-8&quot;)</code> at module import.</li>
            <li><strong>Runtime evidence</strong>: Step 4 ActualResult shows execution took ~5s (not instant), proving <code>_wait_for_toggle_state_change</code> was actually invoked and waited the full timeout — NOT a NameError silent skip.</li>
          </ol>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Conclusion</strong>: V8 shared lift is wired correctly — no breakage. The real root cause is upstream (Step 3/4 click was a no-op: <code>dom_hash_delta=0, no_effect=true</code>), which is a chained-locator data problem (recorder did not capture <code>card_selector</code>), NOT a V8 wiring issue. This is why dump diagnostics was added (P-Diag-SwitchDump) to inspect the actual matched card+switch outerHTML.
          </p>
        </div>

        {/* Why "No Gate" Matters */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #d48806' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#d48806' }}>
            <i className="fas fa-bullseye" style={{ marginRight: 6 }} />Why "No Gate" Design (Dump Only, No Behavioral Branch)
          </h5>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '0 0 8px 0' }}>
            V8 dump diagnostics follow a strict principle: <strong>attach diagnostic data to the return JSON, do NOT add new if-branches</strong>. Rationale:
          </p>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fff7e6', borderBottom: '1px solid #d48806' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>Approach</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Cost</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Risk</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={{ padding: 4, borderTop: '1px solid #eee' }}>Add gate: <code>if role != &quot;switch&quot;: abort</code></td>
                <td style={{ padding: 4, color: '#f5223d' }}>Latency +1 evaluate() per click</td>
                <td style={{ padding: 4, color: '#f5223d' }}>False negative on shadcn variants → silent skip</td>
              </tr>
              <tr>
                <td style={{ padding: 4, borderTop: '1px solid #eee' }}><strong>Dump only: attach outerHTML to JSON</strong></td>
                <td style={{ padding: 4, color: '#52c41a' }}>+1 evaluate() (already inside try/except)</td>
                <td style={{ padding: 4, color: '#52c41a' }}>Zero behavioral change — only adds visibility</td>
              </tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Rule</strong>: gates change behavior (risky); dumps add visibility (safe). When investigating a failure, always dump first — only add a gate after dump evidence proves the gate is necessary.
          </p>
        </div>

        {/* Closed-Loop Invariants */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, borderLeft: '4px solid #52c41a' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#389e0d' }}>
            <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />Closed-Loop Invariants (Always True After V8)
          </h5>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>Invariant 1</strong>: Any helper defined in shared_ui_helpers.py.tpl is callable from every project template — no import needed, no per-project wiring.</li>
            <li><strong>Invariant 2</strong>: A project template can always override a shared helper by defining the same name (with <code># OVERRIDDEN</code> marker for manifest compliance).</li>
            <li><strong>Invariant 3</strong>: Deleting a local helper definition NEVER breaks call sites — Python late-binding falls back to the shared version automatically.</li>
            <li><strong>Invariant 4</strong>: helper_manifest.py detects orphan (defined but never called) and duplicate (defined in 2+ files without override marker) — surfaces in CapabilityInsights UI.</li>
            <li><strong>Invariant 5</strong>: Template hash includes shared helpers → FastPath cached capabilities are invalidated when shared_ui_helpers.py.tpl changes.</li>
          </ul>
        </div>
      </div>
    ),
  },
  {
    id: 'ui-drift-detection',
    icon: 'fas fa-satellite-dish',
    name: 'UI Drift Detection & DOM Snapshot Store',
    completed: 1,
    total: 1,
    overview:
      'Proactive live-site DOM change detection (spec ui-drift-auto-detection, Task 4). The drift detector drives a logged-in Playwright browser over EVERY nav-menu page of the project, harvests all interactive elements, and imports the snapshot batch into the C# backend database (DomCensusSnapshotEntity — the persistent, cross-machine truth). On every subsequent run it diffs the latest two batches by the (PageName, ElementLabel) identity key, saves the drift report, and marks each affected test case as drifted with a human-readable detail — every other case is marked clean. The Library page "UI updated / not updated" column reads this UiDriftStatus directly. First run records the baseline only: no diff, no case updates. All HTTP contract details (6 TestCase endpoints) are isolated in a thin client so the detector stays contract-agnostic.',
    capabilities: [
      'SCAN — full_page_scanner visits every nav-menu page and harvests ALL interactive elements, not just registry-known ones — newly online elements are discovered automatically.',
      'IMPORT — the snapshot batch is POSTed to /TestCase/ImportDomCensusSnapshot and persisted one row per element in the DomCensusSnapshotEntity table (dealforce baseline: 866 rows across 12 pages). Row shape: PageName, Url, ElementLabel, ElementType, Visible, Enabled, Count, InModal.',
      'FETCH + DIFF — GET the latest 2 batches (GetDomCensusBatches, ordered by ProbeTime desc) plus their snapshot rows (GetDomCensusSnapshotList), then a pure-function diff on the (PageName, ElementLabel) key classifies each element as Added / Removed / Changed (Visible, Enabled, or Count changed). Unit-testable without a browser or a backend.',
      'REPORT — diff rows are POSTed to /TestCase/SaveUiDriftReport with ChangeType ∈ {Added, Removed, Changed}. Empty diffs SKIP the call (the backend rejects empty Items) — two identical batches produce zero report rows.',
      'MARK — the project test cases are fetched (GetTestCasePageList) and matched against Removed/Changed elements by exact label on the same page (same matching style as the precheck). Affected cases get UiDriftStatus=drifted with a detail such as "Button \'+ New Deal\' no longer present on HistoricalPage (batch <id>)"; all other cases get clean. UpdateUiDriftStatus writes the verdicts the Library page displays.',
      'SMOKE (opt-in, --generate-smoke-cases) — for every Added element, build a minimal review-required smoke case (navigate → click/fill → verify visible) and import it via the EXISTING case_importer in incremental mode. NON-BLOCKING: a smoke-gen failure logs a warning and never breaks drift detection.',
      'Baseline + truth semantics — with only 1 batch in DB the run stops after IMPORT with "first batch — baseline recorded, N pages / M elements". The DB remains the cross-machine truth; a local ui_drift_detection_report.json (batch ids, diff rows, verdict counts) is written to notes/<project>/harness/ for debugging only.',
    ],
    architecture:
      'SCAN (full_page_scanner, live app) → IMPORT (DomCensusSnapshotEntity) → FETCH (latest 2 batches) → DIFF (Added/Removed/Changed) → REPORT (SaveUiDriftReport) → MARK (UpdateUiDriftStatus → Library UI) → SMOKE (opt-in case_importer)',
    specs: [
      { name: 'ui-drift-auto-detection spec — Task 4 (Drift Detector pipeline)' },
      { name: 'drift_api_client.py — isolated HTTP contract (6 TestCase endpoints)' },
    ],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* 7-Stage Pipeline Diagram */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-project-diagram" style={{ marginRight: 4 }} />UI Drift Detection — 7-Stage Pipeline
          </h4>
          <pre style={{ background: 'transparent', padding: 0, color: '#52c41a', fontSize: 11, lineHeight: 1.8, overflow: 'auto', margin: 0 }}>
{`drift_detector.py (orchestrator)                     C# TestCaseController (YiSha.Admin.WebApi)
┌──────────────────────────────────────┐
│ 1. SCAN   full_page_scanner          │   logged-in Playwright browser
│          every nav-menu page ────────┼──► live app (ALL interactive elements)
│                                      │   → new online elements discovered too
│ 2. IMPORT POST snapshot batch        │
│          Items:[{PageName,Url,      ─┼──► /TestCase/ImportDomCensusSnapshot
│            ElementLabel,ElementType, │        ┌─────────────────────────────┐
│            Visible,Enabled,Count,    │        │ DB: DomCensusSnapshotEntity │
│            InModal}]                 │        │ (row per element per batch) │
│                                      │        └─────────────────────────────┘
│ 3. FETCH  GET latest 2 batches       │
│          + snapshot rows            ─┼──► /TestCase/GetDomCensusBatches?top=2
│                                      │    /TestCase/GetDomCensusSnapshotList
│ 4. DIFF   pure function             │
│          key = (PageName,            │   Batch[prev] vs Batch[latest]
│            ElementLabel)             │   → Added | Removed | Changed
│                                      │     (Visible / Enabled / Count)
│ 5. REPORT POST diff rows            ─┼──► /TestCase/SaveUiDriftReport
│          SKIP when diff is empty     │   (backend rejects empty Items —
│                                      │    identical batches → 0 rows)
│ 6. MARK   match case steps vs       │
│          Removed/Changed by exact    ─┼──► /TestCase/GetTestCasePageList
│          label on the same page      │   /TestCase/UpdateUiDriftStatus
│          affected → drifted + detail │        ┌─────────────────────────────┐
│          all others → clean          │        │ TestCase.UiDriftStatus      │
│                                      │        │ → Library "UI updated?" col │
│ 7. SMOKE  (opt-in --generate-       │        └─────────────────────────────┘
│          smoke-cases) Added elements │
│          → minimal review-required  ─┼──► case_importer (incremental —
│            navigate→click→verify     │    nothing deleted/auto-executed)
└──────────────────────────────────────┘

First run: only 1 batch in DB → save baseline, log "first batch — baseline
recorded, N pages / M elements", STOP (no diff, no case updates).`}
          </pre>
        </div>

        {/* Snapshot Store Shape */}
        <div style={{ padding: 16, background: '#f0f5ff', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #0066ff' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#0066ff' }}>
            <i className="fas fa-database" style={{ marginRight: 6 }} />How the DOM Snapshot Is Stored (per batch, per element)
          </h5>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#f0f5ff', borderBottom: '1px solid #0066ff' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>Column</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Meaning</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Role in the diff</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>BatchId</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>One scan run of the whole project</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Diff unit — always compare exactly 2 consecutive batches</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>ProbeTime</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>When the batch was captured (UTC)</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Batches are ordered by ProbeTime desc — Data[0] is the latest</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>PageName</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Which page the element lives on</td><td style={{ padding: 4, borderTop: '1px solid #eee' }} rowSpan={2}>Composite identity key — the SAME pair in both batches is the same logical element; presence/attribute deltas become Added/Removed/Changed</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>ElementLabel</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Visible label (button text, field label…)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>ElementType / Url / InModal</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Descriptor context</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Persisted for diagnosis and smoke-case building</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>Visible / Enabled / Count</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Runtime state of the element</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Any delta on the same key → Changed</td></tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Why a snapshot table, not a live comparison?</strong> Batches are immutable history. Any two runs can be compared retroactively (top=N batches are fetchable), drift can be attributed to a specific batch id in case details, and the store works across machines — the local JSON artifact is only a debug convenience.
          </p>
        </div>

        {/* Worked Example: dealforce */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #52c41a' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#389e0d' }}>
            <i className="fas fa-clipboard-check" style={{ marginRight: 6 }} />Verified End-to-End on dealforce (2 consecutive runs, no UI change)
          </h5>
          <ol style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>Run 1 (baseline)</strong>: scanner covered 12 pages → <code>ImportDomCensusSnapshot</code> persisted <strong>866 rows</strong> in DomCensusSnapshotEntity. Only 1 batch existed → run stopped with "first batch — baseline recorded" (no diff, no case updates).</li>
            <li><strong>Run 2 (diff)</strong>: second batch imported; <code>GetDomCensusBatches</code> returned both; the pure-function diff over the (PageName, ElementLabel) key found <strong>0 Added / 0 Removed / 0 Changed</strong> → SaveUiDriftReport correctly SKIPPED (empty items are rejected by the backend) → <code>report_rows=0</code>.</li>
            <li><strong>MARK</strong>: all <strong>229 business cases</strong> were matched against an empty Removed/Changed set → every case written back with <code>UiDriftStatus=clean</code>. The Library page now shows "not updated" for the whole project.</li>
          </ol>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Failure semantics</strong>: when a later run does detect drift — e.g. a Removed "＋ New Deal" button on HistoricalPage — every case whose step references that exact label on that page flips to <code>drifted</code> with a human-readable detail ("Button &apos;+ New Deal&apos; no longer present on HistoricalPage (batch &lt;id&gt;)"). Case execution keeps running; drift is a quality signal, not a hard gate.
          </p>
        </div>

        {/* Status Set + Matching Rules */}
        <div style={{ padding: 16, background: '#fff7e6', borderRadius: 8, borderLeft: '4px solid #d48806' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#d48806' }}>
            <i className="fas fa-list-check" style={{ marginRight: 6 }} />Closed Sets &amp; Matching Rules (contract-guarded)
          </h5>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>UiDriftStatus ∈ {'{'}clean, drifted, not_checked{'}'}</strong> — written only via UpdateUiDriftStatus; the Library page renders it as the "UI updated / not updated" column.</li>
            <li><strong>ChangeType ∈ {'{'}Added, Removed, Changed{'}'}</strong> — Added = new (PageName, ElementLabel) in the latest batch; Removed = key missing; Changed = key present but Visible/Enabled/Count differs.</li>
            <li><strong>Case matching</strong>: exact label match on the same page only (no fuzzy/substring) — identical style to the precheck&apos;s drift annotation, so precheck and post-detection never disagree about the same element.</li>
            <li><strong>Empty-diff contract</strong>: SaveUiDriftReport and UpdateUiDriftStatus reject empty Items — the client skips both calls instead of sending no-ops.</li>
            <li><strong>Auth &amp; base URL</strong>: Bearer ApiToken via POST /User/Login (HARNESS_LOGIN_USER/PASSWORD, cached per api_base); base URL resolution: explicit arg → HARNESS_API_BASE_URL env → AppConfig.UPLOAD_SERVER_URL → http://localhost:5001.</li>
          </ul>
        </div>

        {/* One-Click Recovery Poll Watermark */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, marginTop: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-heart-pulse" style={{ marginRight: 4 }} />One-Click Drift Recovery — Rerun Poll Freshness Watermark
          </h4>
          <pre style={{ background: 'transparent', padding: 0, color: '#52c41a', fontSize: 11, lineHeight: 1.8, overflow: 'auto', margin: 0 }}>
{`drift_recovery.py (one-click recovery)              TestCaseRunHistoryEntity (DB truth)
┌───────────────────────────────────────────┐
│ 1. TRIAGE  drift report items → rerun /  │
│            regenerate / smoke buckets     │
│                                           │
│ 2. BASELINE  capture watermark BEFORE    │   watermark = {case_id: {
│            EVERY enqueue — the enqueue   │       history_id,       (row Id)
│            itself touches the row, so a  │       modify_time,      (BaseModifyTime)
│            post-enqueue snapshot is      │   }}
│            already "the answer"          │
│                                           │
│ 3. ENQUEUE POST EnqueueAllForProject ────┼──► exactly ONE row per case touched:
│            (TestCaseIds, EnvironmentId)  │      first-ever rerun → row INSERTED
│                                          │      re-rerun         → SAME row REUSED
│ 4. EXECUTOR runs the case against the   │        (Id kept; BaseCreateTime /
│            live app and settles the row  │         RunBatchGuid reset in place)
│                                          │
│ 5. POLL every 20s (cap 600s per case)   │   ┌───────────────────────────────────┐
│    FRESH row = beats the watermark on   │   │ completion bumps BaseModifyTime   │
│      Id &gt; baseline_id        (new row)  │   │ to == EndRunTime (verified live)  │
│      OR modify_time &gt; baseline (reuse)  │   └───────────────────────────────────┘
│    stale row → keep waiting             │
│                                           │
│ 6. RECONCILE  passed → UiDriftStatus    │
│    clean, failed → drifted (kept);      │
│    recovery suite := still-drifted set  │
└───────────────────────────────────────────┘

Rule: FRESH = (Id strictly greater) OR (BaseModifyTime strictly greater);
otherwise the row is stale (pre-rerun) and the poller keeps waiting until the
per-case cap expires → after="not_run".`}
          </pre>
        </div>

        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, marginBottom: 12, borderLeft: '4px solid #cf1322' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#cf1322' }}>
            <i className="fas fa-bug" style={{ marginRight: 6 }} />Two Poll Defects Found by E2E (and the Dual-Watermark Fix)
          </h5>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 12, color: '#4a5568', lineHeight: 1.8 }}>
            <li><strong>Defect 1 — baseline race</strong>: the watermark was snapshotted AFTER the enqueue call. <code>EnqueueAllForProject</code> inserts the history row synchronously, so the baseline recorded the rerun row itself and the strict-greater-Id check could never accept the outcome — the poll ran to its 10-min cap and reported <code>after=&quot;not_run&quot;</code> although the rerun had finished in 56 s. Fix: <code>_baseline_history_ids()</code> now runs BEFORE every <code>_enqueue_cases()</code> call.</li>
            <li><strong>Defect 2 — in-place row reuse (same Id)</strong>: for a case that ALREADY has a history row, the endpoint REUSES that row — same Id, with BaseCreateTime/RunBatchGuid reset. Polling for &quot;a newer row Id&quot; is structurally impossible on any re-rerun. Live evidence (E2E round 2): row <code>1016516390628106241</code> kept its Id across two runs while BaseCreateTime moved 16:00:08 → 16:30:24 and BaseModifyTime landed exactly == EndRunTime (16:31:21). Fix: <code>_is_fresh_row()</code> accepts a row as this run&apos;s outcome when it beats the watermark on EITHER field.</li>
          </ul>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11, marginTop: 10 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #cf1322' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>Watermark field</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Beats baseline when</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Covers</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>history_id (row Id)</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>strictly greater</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>rows INSERTED by the enqueue (first-ever rerun of a case)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>modify_time (BaseModifyTime)</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>strictly greater (executor sets it == EndRunTime on completion)</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>rows REUSED in place (every re-rerun — the common case)</td></tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Why it matters for the Suite page</strong>: the reconcile step flips passed cases to <code>clean</code> right after the poll accepts the outcome, so the one-click recovery button dims in the SAME run — no stale drifted badge, no duplicate rerun on the next click. Code anchors: <code>semantic_harness/_90_pipeline/drift_recovery.py</code> → <code>_baseline_history_ids()</code> / <code>_is_fresh_row()</code>; regression-tested in <code>test_drift_recovery.py</code> (ordering test + 5 watermark cases).
          </p>
        </div>
      </div>
    ),
  },
  {
    id: 'scenario-catalog-v2',
    icon: 'fas fa-layer-group',
    name: 'Scenario Catalog v2 — Diversity Expansion',
    completed: 1,
    total: 1,
    overview:
      'Case generator scenario matrix expansion: ~50 → 68 entries. The catalog now spans page-level primitives (P1-P29), element-level scenarios (P30-P47, dispatched via element_case_builder), 12 variants (4 base + 8 new negative/edge twists), cross-page journeys (P53-P55, routed from ontology cross_object_flows, parent-page-only, capability-gated) and composites (P60-P62, capability-gated, depth ≤ 3, deduped by content signature (page, scenario_id, sha256(intent sequence)[0:12])). A gap-driven loop closes the coverage cycle: case_generator_v2 --from-gap-report reads coverage_gap_report.json, generates in priority order (uncovered scenarios → variants → composites), and writes per-page new/duplicate stats with an explicit zero_new_pages WARNING when a page yields nothing new.',
    capabilities: [
      'PAGE-LEVEL PRIMITIVES P1-P29 (29) — one scenario per page-level test_point (CRUD, search, sort, pagination, export, bulk select…).',
      'ELEMENT-LEVEL P30-P47 (18) — dispatched via element_case_builder so buttons, form fields, tabs and table columns get dedicated per-element coverage.',
      'VARIANTS ×12 — base P1-Boundary / P1-Duplicate / P3-Cancel / P4-NoResult plus 8 NEW twists: P2-Update-Cancel, P5-Modal-Cancel, P11-Tab-DeepLink, P12-Pagination-Boundary, P13-Export-Empty, P17-Sort-Restore, P24-Clone-Then-Edit, P29-BulkSelect-Cancel.',
      'CROSS-PAGE JOURNEYS P53-P55 — create-in-A-verify-in-B / update-in-B-verify-in-A / delete-in-B-verify-gone-in-A, routed from ontology cross_object_flows, generated on the parent page only and capability-gated.',
      'COMPOSITES P60-P62 — Search+Sort / Filter+Export / Filter+Paginate+BulkSelect; capability-gated, composition depth ≤ 3, deduped by content signature (page, scenario_id, sha256(intent sequence)[0:12]).',
      'GAP-DRIVEN LOOP — case_generator_v2 --from-gap-report reads coverage_gap_report.json and generates in priority order: uncovered scenarios → variants → composites.',
      'PER-PAGE STATS — gap_generation_stats.json records per-page new/duplicates counts and raises an explicit zero_new_pages WARNING when a page yields nothing new (catalog saturated for that page).',
    ],
    architecture:
      'coverage_gap_report.json → case_generator_v2 --from-gap-report (priority: uncovered / variants / composites) → 68-entry catalog → gap_generation_stats.json (per-page new/duplicates + zero_new_pages WARNING)',
    specs: [
      { name: 'case_generator_v2 — scenario catalog v2 (P1-P29 / P30-P47 / ×12 variants / P53-P55 / P60-P62)' },
      { name: 'element_case_builder — element-level scenario dispatch (P30-P47)' },
      { name: 'coverage_gap_report.json — gap-driven loop (case_generator_v2 --from-gap-report)' },
    ],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* Scenario Catalog v2 Diagram */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-layer-group" style={{ marginRight: 4 }} />Scenario Catalog v2 — 68-Entry Diversity Matrix &amp; Gap-Driven Loop
          </h4>
          <pre style={{ background: 'transparent', padding: 0, color: '#52c41a', fontSize: 11, lineHeight: 1.8, overflow: 'auto', margin: 0 }}>
{`Scenario Catalog v2 — 68 entries (was ~50)                    case_generator_v2
┌──────────────────────────────────────────────────────────────────────────┐
│ PAGE-LEVEL PRIMITIVES  P1-P29   29   one per page-level test_point       │
│                                      (CRUD / search / sort / export)     │
│ ELEMENT-LEVEL          P30-P47  18   dispatched via element_case_        │
│                                      builder (per-element semantics)     │
│ VARIANTS               x12           4 base + 8 NEW (this week):         │
│   base:  P1-Boundary   P1-Duplicate   P3-Cancel      P4-NoResult         │
│   NEW:   P2-Update-Cancel       P5-Modal-Cancel                          │
│          P11-Tab-DeepLink       P12-Pagination-Boundary                  │
│          P13-Export-Empty       P17-Sort-Restore                         │
│          P24-Clone-Then-Edit    P29-BulkSelect-Cancel                    │
│ CROSS-PAGE JOURNEYS    P53-P55   3   routed from ontology                │
│                                      cross_object_flows;                 │
│   P53  create-in-A > verify-in-B     parent-page-only,                   │
│   P54  update-in-B > verify-in-A     capability-gated                    │
│   P55  delete-in-B > verify-gone-in-A                                    │
│ COMPOSITES             P60-P62   3   capability-gated, depth <= 3:       │
│   P60  Search + Sort     P61  Filter + Export                            │
│   P62  Filter + Paginate + BulkSelect                                    │
│   dedup key = (page, scenario_id, sha256(intent sequence)[0:12])         │
└──────────────────────────────────────────────────────────────────────────┘

GAP-DRIVEN LOOP  (case_generator_v2 --from-gap-report)
  coverage_gap_report.json
        │   priority: uncovered scenarios → variants → composites
        ▼
  supplementary generation ──► gap_generation_stats.json
        │                      per-page: new N / duplicates M
        ├── zero_new_pages ──► WARNING — page saturated (reruns only;
        │                      no catalog scenario left for it)
        └── new cases ──► incremental import (review-required)`}
          </pre>
        </div>

        {/* Catalog Composition Table */}
        <div style={{ padding: 16, background: '#f6ffed', borderRadius: 8, borderLeft: '4px solid #52c41a' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#389e0d' }}>
            <i className="fas fa-list-check" style={{ marginRight: 6 }} />Catalog Composition (counts per category)
          </h5>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#f6ffed', borderBottom: '1px solid #52c41a' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>Category</th>
                <th style={{ padding: 6, textAlign: 'left' }}>IDs</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Count</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Routing &amp; constraints</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontWeight: 600 }}>Page-level primitives</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>P1-P29</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>29</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>page-level test_points → scenario templates (CRUD / search / sort / pagination / export / bulk select)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontWeight: 600 }}>Element-level</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>P30-P47</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>18</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>dispatched via element_case_builder (per-element semantics)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontWeight: 600 }}>Variants</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>×12</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>12</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>4 base (P1-Boundary, P1-Duplicate, P3-Cancel, P4-NoResult) + 8 NEW negative / edge twists (see diagram)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontWeight: 600 }}>Cross-page journeys</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>P53-P55</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>3</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>routed from ontology cross_object_flows; parent-page-only; capability-gated</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee', fontWeight: 600 }}>Composites</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>P60-P62</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>3</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>capability-gated; depth ≤ 3; dedup key (page, scenario_id, sha256(intent sequence)[0:12])</td></tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Gap-driven loop in practice</strong>: run case_generator_v2 with --from-gap-report pointing at coverage_gap_report.json. Generation order is priority-driven — uncovered scenarios first, then variants, then composites. gap_generation_stats.json records per-page new/duplicates counts and lists zero_new_pages, so a saturated page shows up as an explicit WARNING instead of silently producing duplicate cases.
          </p>
        </div>
      </div>
    ),
  },
  {
    id: 'stage-contract-gates',
    icon: 'fas fa-door-closed',
    name: 'Stage Contract Gates — Fail-Fast Boundary Validation',
    completed: 1,
    total: 1,
    overview:
      'stage_contracts.py encodes 6 historical cross-stage incidents as declarative fail-fast rules validated at every pipeline stage boundary. After each stage completes, run_pipeline validates the stage output artifact and ABORTS before the next stage starts when an error-severity violation is found — the abort error names the artifact, field, rule id and upstream hint, and all violations are persisted to contract_violations.json next to the run artifacts. Generic per-stage checks (JSON parseable, required top-level fields, promised collections non-empty, unicode-safe labels) run at all 17 STAGE_ORDER stages. The IntentHints Python↔C# 5-field whitelist (StepNo / Action / Target / LlmFallbackEligible / Source) is locked by a source-parsing consistency test. --contracts-off is an explicit escape hatch that skips the checks and logs a loud warning.',
    capabilities: [
      'FAIL-FAST AT 17 STAGE BOUNDARIES — source_probe → auto_execute: every stage that produces a file artifact is validated BEFORE the next stage starts.',
      'RULE 1 unicode_label_conservation (census → semantic_builder) — non-ASCII menu/page labels must be conserved; a drop means emoji/non-ASCII labels were ASCII-filtered (real incident: 12/14 nav tabs lost). Conscious override via unicode_label_override.',
      'RULE 2 intent_hints_required_fields (import boundary) — intent_hint.action must be non-empty; an assertion that declares an operator keeps its expected key (falsy expected:false is legitimate); step-level expectations must leave an assertion trace in the hint.',
      'RULE 3 no_placeholder_residue (post-resolver) — no unsubstituted {UPPER_SNAKE} tokens such as {FAST_TIMEOUT} in case step text (real incident: NameError at runtime).',
      'RULE 4 hint_action_alignment (standardize) — per case, the intent-hint count must equal the step/action count (real incident: LLM batch response position-index trust misaligned hints).',
      'RULE 5 resolved_url_preserved (standardize) — resolved_url values present before standardize must be identical after (real incident: overwritten during standardize).',
      'RULE 6 template_fingerprint_present (precheck) — precheck_results.json must carry a non-empty verify_template_fingerprint so --from-stage cannot reuse stale precheck verdicts.',
      'ACTIONABLE ABORTS — every violation carries stage / rule_id / artifact / field_or_location / detail / upstream_hint and is written to contract_violations.json next to the run artifacts.',
      '--contracts-off ESCAPE HATCH — skips boundary checks with a loud WARNING ("cross-stage regressions will NOT be caught").',
      'INTHINTS WHITELIST LOCKED — the Python↔C# 5-field IntentHints shape {StepNo, Action, Target, LlmFallbackEligible, Source} is guarded by a source-parsing consistency test.',
    ],
    architecture:
      'stage output artifact → stage_contracts.validate_stage_output (6 incident rules + generic checks) → violation? ABORT + contract_violations.json : proceed to next stage',
    specs: [
      { name: 'stage_contracts.py — declarative inter-stage contract registry (6 historical incident rules)' },
      { name: 'run_pipeline.py — boundary checks + contract_violations.json + --contracts-off escape hatch' },
    ],
    extraContent: (
      <div style={{ marginTop: 16 }}>
        {/* Stage Contract Gates Diagram */}
        <div style={{ padding: 20, background: '#0a1a2f', borderRadius: 12, marginBottom: 16, color: 'white' }}>
          <h4 style={{ margin: '0 0 16px 0', fontSize: 14, color: 'white', display: 'flex', alignItems: 'center', gap: 8 }}>
            <i className="fas fa-door-closed" style={{ marginRight: 4 }} />Stage Contract Gates — Fail-Fast Validation at Every Stage Boundary
          </h4>
          <pre style={{ background: 'transparent', padding: 0, color: '#52c41a', fontSize: 11, lineHeight: 1.8, overflow: 'auto', margin: 0 }}>
{`stage_contracts.py — fail-fast validation at EVERY stage boundary (Task 5)
Each stage output artifact is validated BEFORE the next stage starts;
an error-severity violation → ABORT the pipeline (actionable error).

 1 source_probe             ──► [G]
 2 entity_classification    ──► [G]
 3 stage_1_6_cq_qa          ──► [G]
 4 runtime_census           ──► [G]
 5 semantic_builder         ──► [G1]  unicode label conservation
                                      (census → semantic; incident: 12/14
                                       nav tabs lost to ASCII filtering)
 6 semantic_finalize        ──► [G]
 7 ontology_audit           ──► [G]  (P2-A freshness gate)
 8 case_generator           ──► [G]
 9 scenario_coverage_check  ──► [G]
10 standardize              ──► [G4]  hint-count == action-count
                            ──► [G5]  resolved_url preserved through
                                      standardize (before == after)
11 resolver                 ──► [G3]  no {TOKEN} placeholder residue
12 whole_case_validation    ──► [G]
13 validation               ──► [G]
14 capabilitygap_processing ──► [G]
15 precheck                 ──► [G6]  verify_template_fingerprint present
                                      (blocks stale precheck cache reuse)
16 import_postprocess       ──► [G2]  IntentHints required fields:
                                      action non-empty; assertion keeps
                                      expected (expected:false legit);
                                      step expectation → assertion trace
17 auto_execute (opt-in)    ──► DB-only enqueue, no file artifact

 [G] generic checks: JSON parses, required fields present, promised
     collections non-empty, labels unicode-safe (no mojibake/empty)

 VIOLATION (error severity) → ABORT BEFORE the next stage:
   error names artifact / field_or_location / rule_id / upstream_hint
   ──► persisted to contract_violations.json (next to run artifacts)

 ESCAPE HATCH: --contracts-off → checks skipped + LOUD WARNING
   "(--contracts-off) — cross-stage regressions will NOT be caught"

 IntentHints Python ↔ C# 5-field whitelist (locked by a source-parsing
 consistency test): { StepNo, Action, Target, LlmFallbackEligible, Source }`}
          </pre>
        </div>

        {/* Incident → Gate Map */}
        <div style={{ padding: 16, background: '#fff1f0', borderRadius: 8, borderLeft: '4px solid #cf1322' }}>
          <h5 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#cf1322' }}>
            <i className="fas fa-bug" style={{ marginRight: 6 }} />Six Historical Incidents → Six Contract Gates (all error-severity)
          </h5>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
            <thead>
              <tr style={{ background: '#fff1f0', borderBottom: '1px solid #cf1322' }}>
                <th style={{ padding: 6, textAlign: 'left' }}>Historical incident</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Rule (gate)</th>
                <th style={{ padding: 6, textAlign: 'left' }}>Boundary stage</th>
              </tr>
            </thead>
            <tbody>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Emoji / non-ASCII nav labels ASCII-filtered — 12/14 nav tabs lost</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>unicode_label_conservation</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>semantic_builder (census → semantic)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}><code>expected:false</code> stripped at the import boundary</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>intent_hints_required_fields</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>import_postprocess</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Unsubstituted FAST_TIMEOUT-style token → NameError at runtime</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>no_placeholder_residue</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>resolver (post-resolver)</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>LLM batch position-index trust misaligned hints vs actions</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>hint_action_alignment</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>standardize</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>resolved_url overwritten during standardize</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>resolved_url_preserved</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>standardize</td></tr>
              <tr><td style={{ padding: 4, borderTop: '1px solid #eee' }}>Template fingerprint mismatch → stale precheck cache via --from-stage</td><td style={{ padding: 4, borderTop: '1px solid #eee', fontFamily: 'monospace' }}>template_fingerprint_present</td><td style={{ padding: 4, borderTop: '1px solid #eee' }}>precheck</td></tr>
            </tbody>
          </table>
          <p style={{ fontSize: 12, color: '#4a5568', margin: '8px 0 0 0' }}>
            <strong>Aborts are actionable</strong>: every violation carries stage / rule_id / artifact / field_or_location / detail / upstream_hint and is persisted to contract_violations.json next to the run artifacts. The IntentHints Python↔C# 5-field whitelist (StepNo / Action / Target / LlmFallbackEligible / Source) is locked by a source-parsing consistency test; --contracts-off stays available as an explicit escape hatch that logs a loud warning.
          </p>
        </div>
      </div>
    ),
  },
];

export default function Documentation() {
  const [showBackToTop, setShowBackToTop] = useState(false);
  const [activeSection, setActiveSection] = useState<string>('');
  const sectionRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const isScrollingRef = useRef(false);

  const setSectionRef = useCallback((id: string, el: HTMLDivElement | null) => {
    if (el) {
      sectionRefs.current.set(id, el);
    } else {
      sectionRefs.current.delete(id);
    }
  }, []);

  useEffect(() => {
    const handleScroll = () => {
      setShowBackToTop(window.scrollY > 400);
    };
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        if (isScrollingRef.current) return;
        const visibleEntries = entries.filter((e) => e.isIntersecting);
        if (visibleEntries.length > 0) {
          const topEntry = visibleEntries.reduce((prev, curr) =>
            prev.boundingClientRect.top < curr.boundingClientRect.top ? prev : curr
          );
          const sectionId = topEntry.target.id;
          if (sectionId) {
            setActiveSection(sectionId);
          }
        }
      },
      {
        rootMargin: '-80px 0px -60% 0px',
        threshold: 0,
      }
    );

    CATEGORIES.forEach((cat) => {
      const el = document.getElementById(cat.id);
      if (el) observer.observe(el);
    });

    return () => observer.disconnect();
  }, []);

  const handleSidebarClick = (id: string) => {
    setActiveSection(id);
    isScrollingRef.current = true;
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      setTimeout(() => {
        isScrollingRef.current = false;
      }, 800);
    }
  };

  const scrollToTop = () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const renderSpecBadges = (specs: SpecRef[]) => (
    <div className={styles['spec-list']}>
      {specs.map((spec) => (
        <span key={spec.name} className={styles['spec-badge']}>
          <i className="fas fa-file-code" style={{ marginRight: 4, fontSize: 10 }} />
          {spec.name}
        </span>
      ))}
    </div>
  );

  const renderArchitecture = (arch: string) => (
    <div className={styles['arch-mini']}>
      {arch.split(' → ').map((step, idx, arr) => (
        <span key={step} className={styles['arch-step-group']}>
          <span className={styles['arch-step']}>{step}</span>
          {idx < arr.length - 1 && <i className={`fas fa-long-arrow-alt-right ${styles['arch-arrow']}`} />}
        </span>
      ))}
    </div>
  );

  return (
    <div className={styles['docs-page']}>
      <aside className={styles.sidebar}>
        <div className={styles['sidebar-inner']}>
          <div className={styles['sidebar-title']}>
            <i className="fas fa-book" style={{ marginRight: 8 }} />
            Features
          </div>
          <nav className={styles['sidebar-nav']}>
            {CATEGORIES.map((cat) => (
              <button
                key={cat.id}
                className={`${styles['sidebar-link']} ${activeSection === cat.id ? styles['sidebar-link-active'] : ''}`}
                onClick={() => handleSidebarClick(cat.id)}
                title={cat.name}
              >
                <i className={cat.icon} />
                <span>{cat.shortName}</span>
              </button>
            ))}
          </nav>
          <div className={styles['sidebar-stats']}>
            <div className={styles['sidebar-stat-row']}>
              <span>Specs Completed</span>
              <span className={styles['sidebar-stat-value']}>
                {FEATURES.reduce((s, f) => s + f.completed, 0)}/{FEATURES.reduce((s, f) => s + f.total, 0)}
              </span>
            </div>
            <div className={styles['sidebar-stat-row']}>
              <span>Features Done</span>
              <span className={styles['sidebar-stat-value']}>
                {FEATURES.filter((f) => f.completed === f.total).length}/{FEATURES.length}
              </span>
            </div>
          </div>
        </div>
      </aside>

      <main className={styles['main-content']}>
        <div className={styles['docs-container']}>
          <div className={styles['docs-hero']}>
            <span className={styles['hero-badge']}>
              <i className="fas fa-robot" style={{ marginRight: 6 }} />
              Enterprise AI Quality Governance
            </span>
            <h1>Testing Coworker Documentation</h1>
            <p className={styles['hero-desc']}>
              Technical reference hub for all platform features. From variable management to CI/CD integration,
              every spec, architecture decision, and implementation detail lives here.
            </p>
            <div className={styles['hero-tech-pills']}>
              <span className={styles['tech-pill']}><i className="fas fa-brain" /> ChatGPT 5.2</span>
              <span className={styles['tech-pill']}><i className="fas fa-cube" /> MCP Protocol</span>
              <span className={styles['tech-pill']}><i className="fas fa-code" /> Playwright</span>
            </div>
          </div>

          <div className={styles['features-list']}>
            {FEATURES.map((feature) => {
              const isComplete = feature.completed === feature.total;
              const isDesignOnly = feature.completed === 0;
              return (
                <div
                  key={feature.id}
                  id={feature.id}
                  ref={(el) => setSectionRef(feature.id, el)}
                  className={styles['feature-doc-section']}
                >
                  <div className={styles['feature-header']}>
                    <span className={styles['hero-badge']}>
                      <i className={feature.icon} style={{ marginRight: 6 }} />
                    </span>
                    <h2>{feature.name}</h2>
                    <span
                      className={`${styles['status-badge']} ${
                        isComplete
                          ? styles['status-complete']
                          : isDesignOnly
                          ? styles['status-design']
                          : styles['status-progress']
                      }`}
                    >
                      {isComplete ? '✓' : isDesignOnly ? '◎' : '◐'}{' '}
                      {feature.completed}/{feature.total} Specs{isComplete ? ' Complete' : isDesignOnly ? ' — Design Only' : ' Complete'}
                    </span>
                  </div>

                  <div className={styles['feature-body']}>
                    <div className={styles['feature-overview']}>
                      <h3>Overview</h3>
                      <p>{feature.overview}</p>
                    </div>

                    <div className={styles['feature-capabilities']}>
                      <h3>Key Capabilities</h3>
                      <ul>
                        {feature.capabilities.map((cap) => (
                          <li key={cap}>
                            <i className="fas fa-check-circle" />
                            <span>{cap}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    {feature.architecture && (
                      <div className={styles['feature-architecture']}>
                        <h3>Architecture</h3>
                        {renderArchitecture(feature.architecture)}
                      </div>
                    )}

                    <div className={styles['feature-specs']}>
                      <h3>Specs ({feature.specs.length})</h3>
                      {renderSpecBadges(feature.specs)}
                    </div>

                    {feature.extraContent && (
                      <div className={styles['feature-extra']}>
                        {feature.extraContent}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <div className={styles['docs-footer']}>
            <div>© Centific 2026 · Built on MCP + Playwright · Enterprise AI Quality Governance</div>
            <div>
              <a href="#">Terms</a>
              <a href="#">Privacy</a>
              <a href="#">SOC2/GDPR</a>
              <a href="#">Playwright Integration</a>
            </div>
          </div>
        </div>
      </main>

      {showBackToTop && (
        <button className={styles['back-to-top']} onClick={scrollToTop} title="Back to top">
          <i className="fas fa-chevron-up" />
        </button>
      )}
    </div>
  );
}
