/**
 * DiagnosticSkillsTab — Home page Harness section tab (v8 addition)
 *
 * Presents the five decode-first diagnostic skills created after the
 * 2026-09-03 retrospective (spec: harness-generic-hardening-and-diagnostic-skills)
 * plus the regeneration wave skill that completes the remediation loop:
 *
 *   1. census-reliability-audit   — HARNESS phase  (Stage 2 census artifacts)
 *   2. supervision-gate-audit     — HARNESS phase  (Stage 5 gate rejections)
 *   3. batch-run-failure-triage   — EXECUTION phase (batch run failures)
 *   4. stage-triage               — CROSS-phase    (failure OWNERSHIP triage)
 *   5. precheck-reliability-audit — CROSS-phase    (precheck TRUST audit)
 *   6. wave-pipeline              — HARNESS phase  (one-wave REGENERATION)
 *   7. ontology-freshness-audit   — HARNESS phase  (pre-generation drift GATE)
 *
 *
 * P-Skill-AutoTrigger (2026-09-03): the first three skills run AUTOMATICALLY —
 *   - census-reliability-audit  → pipeline hook after Stage 2 runtime_census
 *     (_72_diagnosis/census_reliability_audit.py → census_reliability_report.json)
 *   - supervision-gate-audit    → pipeline hook after Stage 5 supervision_gate
 *     (_72_diagnosis/supervision_gate_audit.py → supervision_gate_audit.json)
 *   - batch-run-failure-triage  → DiagnosticWorker Step 1.5 for every failed
 *     case (FailureTriageService.cs → DiagnosticReport.triage field)
 * stage-triage (P-Skill-StageTriage, 2026-09-03) is invoked per batch round
 * (10-case cadence): it asks the three-question framework — case-data
 * correctness / element census visibility / cross-case same-element success —
 * plus the DB-vs-MCP-args diff, and assigns each failure category to HARNESS
 * or EXECUTION with an evidence chain BEFORE anyone writes a fix. Misattributed
 * fixes are the round-waster it exists to kill.
 * precheck-reliability-audit (P-Skill-PrecheckAudit, 2026-09-03) audits the
 * TRUST we place in precheck verdicts: it computes the false-positive rate
 * (cases marked PrecheckResult=passed but failing at runtime), then separates
 * the two identical-looking causes — app UI drift (cases stale → regenerate
 * via wave-pipeline) vs precheck defect (checker can't see the failure class
 * → fix the checker). Born from batch 1015607531206090752: 92/100 cases
 * precheck-passed while 100/100 failed at runtime, because executors RETURN
 * failure JSON instead of raising and the precheck only caught exceptions.
 * P-Skill-PrecheckAuditAutomation (2026-09-03): the FP rate is now computed
 * AUTOMATICALLY after every batch by UpdateBatchRunStatusToBatchDetailJob
 * (ComputePrecheckAudit → DebugInfo alert at ≥10% FP over ≥5 precheck-passed
 * cases), so drift is flagged in-run; live-probe deep dives stay on demand.
 * wave-pipeline (P-Skill-WavePipeline) is the AI Native "one-wave" pipeline
 * skill: Wave 1 static scan → Wave 3 merge → Wave 4 case generation, emitting
 * a standardized ai_output.json for the Testing Coworker Project Host. It is
 * the single sanctioned regeneration path once drift is confirmed — hand-
 * editing stale case rows leaves census, routes, and cases inconsistent.
 * Manual invocation remains for out-of-band investigation and cross-case
 * analysis only.
 * ontology-freshness-audit (P2-A, spec close-quality-loop-hint-gate-and-
 * ontology-freshness) is the pipeline stage ontology_audit, running
 * automatically immediately BEFORE case generation: it diffs element_registry
 * against the latest runtime census by (page, label) identity and fails fast
 * when drift exceeds the threshold (default 10%, --ontology-drift-threshold /
 * ONTOLOGY_DRIFT_THRESHOLD) — a stale registry stops at the gate instead of
 * generating cases that fail precheck.
 *
 * The tab answers one question: "when something fails, how do we find the
 * root cause instead of patching symptoms?" The canonical anti-pattern it
 * guards against: extending a step timeout because a step reported
 * "timeout" — the 2026-09-02 DealForce incident turned out to be an
 * IntentHint label mismatch that no timeout could ever fix.
 *
 * Design: Fluent-inspired, restrained palette matching HarnessShowcase,
 * CSS-grid diagrams (no image dependencies), bilingual headings (EN + 中文).
 */
import { Tag } from 'antd';
import React from 'react';

// ── Color tokens (mirror HarnessShowcase restrained palette) ──────────
const C = {
  indigo: '#4338ca',
  indigoLight: '#6366f1',
  indigoBg: '#eef2ff',
  emerald: '#059669',
  emeraldLight: '#10b981',
  emeraldBg: '#ecfdf5',
  amber: '#d97706',
  amberLight: '#f59e0b',
  amberBg: '#fffbeb',
  red: '#dc2626',
  redBg: '#fef2f2',
  slate: '#1e293b',
  slate2: '#475569',
  slate3: '#64748b',
  slate4: '#94a3b8',
  border: '#e2e8f0',
  borderLight: '#f1f5f9',
  bg: '#ffffff',
  bgAlt: '#f8fafc',
};

const card: React.CSSProperties = {
  background: C.bg, borderRadius: 14, border: `1px solid ${C.border}`,
  padding: '20px 22px', marginBottom: 16,
};
const cardAlt: React.CSSProperties = {
  ...card, background: C.bgAlt, borderColor: C.borderLight,
};

/** Phase badge — distinguishes harness-stage vs execution-stage vs cross-phase skills. */
const PhaseBadge: React.FC<{ phase: 'harness' | 'execution' | 'cross' }> = ({ phase }) => {
  const isHarness = phase === 'harness';
  const isCross = phase === 'cross';
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 5,
      fontSize: 10, fontWeight: 700, textTransform: 'uppercase',
      letterSpacing: '0.05em',
      color: isCross ? '#7c3aed' : isHarness ? C.indigo : C.emerald,
      background: isCross ? '#f5f3ff' : isHarness ? C.indigoBg : C.emeraldBg,
      border: `1px solid ${isCross ? '#ddd6fe' : isHarness ? '#c7d2fe' : '#a7f3d0'}`,
      borderRadius: 999, padding: '2px 10px',
    }}>
      {isCross ? '🧭 Cross-Phase' : isHarness ? '🔧 Harness Stage' : '▶️ Execution Stage'}
    </span>
  );
};

/** One diagnostic skill card: identity, trigger, procedure, evidence. */
const SkillCard: React.FC<{
  icon: string;
  name: string;
  cn: string;
  phase: 'harness' | 'execution' | 'cross';
  purpose: string;
  autoHook: string;
  /** 'auto' (pipeline/worker hook) or 'manual' (per-round / on-demand). */
  hookMode?: 'auto' | 'manual';
  triggers: string[];
  steps: string[];
  hardRule?: string;
  incident: string;
  color: string;
  bg: string;
}> = ({ icon, name, cn, phase, purpose, autoHook, hookMode = 'auto', triggers, steps, hardRule, incident, color, bg }) => (
  <div style={{
    flex: '1 1 300px', minWidth: 300,
    background: C.bg, border: `1px solid ${C.border}`, borderRadius: 12,
    padding: '18px 18px', display: 'flex', flexDirection: 'column', gap: 10,
    borderTop: `3px solid ${color}`,
  }}>
    {/* Identity row */}
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
      <span style={{
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        width: 34, height: 34, borderRadius: 9, background: bg, color,
        fontSize: 17, flexShrink: 0,
      }}>{icon}</span>
      <div style={{ flex: 1, minWidth: 150 }}>
        <div style={{ fontSize: 14, fontWeight: 800, color: C.slate }}>{name}</div>
        <div style={{ fontSize: 11, color: C.slate3 }}>{cn}</div>
      </div>
      <PhaseBadge phase={phase} />
    </div>

    {/* Purpose */}
    <p style={{ fontSize: 12, color: C.slate2, margin: 0, lineHeight: 1.6 }}>{purpose}</p>

    {/* Trigger hook (auto pipeline hook or manual per-round cadence) */}
    <div style={{
      display: 'flex', alignItems: 'flex-start', gap: 7,
      background: hookMode === 'auto' ? C.emeraldBg : C.amberBg,
      border: `1px solid ${hookMode === 'auto' ? '#a7f3d0' : '#fde68a'}`,
      borderRadius: 8,
      padding: '8px 10px', fontSize: 11, color: C.slate2, lineHeight: 1.6,
    }}>
      <span style={{ fontSize: 13, lineHeight: '22px' }}>{hookMode === 'auto' ? '⚡' : '🧭'}</span>
      <div>
        <strong style={{ color: hookMode === 'auto' ? C.emerald : C.amber }}>
          {hookMode === 'auto' ? 'Auto-Trigger · 自动触发:' : 'When to Run · 运行时机:'}
        </strong> {autoHook}
      </div>
    </div>

    {/* When to invoke */}
    <div style={{ background: C.bgAlt, borderRadius: 8, padding: '8px 10px' }}>
      <div style={{ fontSize: 10, fontWeight: 700, color: C.slate3, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4 }}>
        Manual Deep-Dive When · 手动深挖条件
      </div>
      <ul style={{ margin: 0, paddingLeft: 16, fontSize: 11, color: C.slate2, lineHeight: 1.7 }}>
        {triggers.map(t => <li key={t}>{t}</li>)}
      </ul>
    </div>

    {/* Procedure */}
    <div>
      <div style={{ fontSize: 10, fontWeight: 700, color: C.slate3, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>
        Decode-First Procedure · 解码优先流程
      </div>
      <ol style={{ margin: 0, paddingLeft: 18, fontSize: 11, color: C.slate2, lineHeight: 1.8 }}>
        {steps.map((s, i) => (
          <li key={i}>
            <span style={{ color: C.slate, fontWeight: 600 }}>{s.split('—')[0]}</span>
            {s.includes('—') ? `—${s.split('—').slice(1).join('—')}` : ''}
          </li>
        ))}
      </ol>
    </div>

    {/* Hard rule (if any) */}
    {hardRule && (
      <div style={{
        background: C.redBg, border: `1px solid #fecaca`, borderRadius: 8,
        padding: '8px 10px', fontSize: 11, color: C.red, lineHeight: 1.6, fontWeight: 600,
      }}>
        ⛔ {hardRule}
      </div>
    )}

    {/* Proven incident */}
    <div style={{
      marginTop: 'auto', background: C.amberBg, border: `1px solid #fde68a`,
      borderRadius: 8, padding: '8px 10px', fontSize: 11, color: C.slate2, lineHeight: 1.6,
    }}>
      <strong style={{ color: C.amber }}>Proven incident · 实战案例:</strong> {incident}
    </div>
  </div>
);

/** The phase-mapping diagram: where each skill plugs into the lifecycle. */
const PhaseMap: React.FC = () => {
  const cell = (_label: string, _sub: string, active: boolean, tone: string, toneBg: string): React.CSSProperties => ({
    padding: '10px 12px', borderRadius: 8, textAlign: 'center',
    background: active ? toneBg : C.bgAlt,
    border: `1px solid ${active ? tone : C.borderLight}`,
    opacity: active ? 1 : 0.65,
  });
  return (
    <div style={{ display: 'flex', alignItems: 'stretch', gap: 10, flexWrap: 'wrap' }}>
      {/* Harness pipeline span */}
      <div style={{ flex: '2 1 420px', minWidth: 300 }}>
        <div style={{ fontSize: 10, fontWeight: 700, color: C.indigo, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>
          Harness Pipeline (Stages 0-7) · 生成阶段
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8 }}>
          <div style={cell('Stage 2', 'Census', true, '#c7d2fe', C.indigoBg)}>
            <div style={{ fontSize: 12, fontWeight: 700, color: C.slate }}>Census</div>
            <div style={{ fontSize: 9, color: C.slate3 }}>Stage 2</div>
          </div>
          <div style={cell('Stage 5', 'Case Gen + Gate', true, '#c7d2fe', C.indigoBg)}>
            <div style={{ fontSize: 12, fontWeight: 700, color: C.slate }}>Supervision Gate</div>
            <div style={{ fontSize: 9, color: C.slate3 }}>Stage 5</div>
          </div>
          <div style={cell('Stage 7', 'Import', false, C.borderLight, C.bgAlt)}>
            <div style={{ fontSize: 12, fontWeight: 700, color: C.slate4 }}>Import</div>
            <div style={{ fontSize: 9, color: C.slate4 }}>Stage 7</div>
          </div>
          <div style={cell('→', 'DB', false, C.borderLight, C.bgAlt)}>
            <div style={{ fontSize: 12, fontWeight: 700, color: C.slate4 }}>TestCases</div>
            <div style={{ fontSize: 9, color: C.slate4 }}>DB</div>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
          <div style={{
            flex: 1, background: C.bg, border: `1px dashed ${C.indigoLight}`, borderRadius: 8,
            padding: '7px 10px', fontSize: 10, color: C.indigo, textAlign: 'center', fontWeight: 600,
          }}>
            ⚡ AUTO · 🔍 census-reliability-audit — every Stage 2 census
          </div>
          <div style={{
            flex: 1, background: C.bg, border: `1px dashed ${C.indigoLight}`, borderRadius: 8,
            padding: '7px 10px', fontSize: 10, color: C.indigo, textAlign: 'center', fontWeight: 600,
          }}>
            ⚡ AUTO · ⚖️ supervision-gate-audit — every Stage 5 gate run
          </div>
          <div style={{
            flex: 1, background: C.bg, border: `1px dashed ${C.amberLight}`, borderRadius: 8,
            padding: '7px 10px', fontSize: 10, color: C.amber, textAlign: 'center', fontWeight: 600,
          }}>
            ⚡ AUTO · 🕰️ ontology-freshness-audit — before every generation
          </div>
        </div>
      </div>

      {/* Arrow */}
      <div style={{ display: 'flex', alignItems: 'center', fontSize: 22, color: C.slate4, padding: '0 4px' }}>
        →
      </div>

      {/* Execution span */}
      <div style={{ flex: '1 1 240px', minWidth: 220 }}>
        <div style={{ fontSize: 10, fontWeight: 700, color: C.emerald, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6 }}>
          Execution (Batch Run) · 执行阶段
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 8 }}>
          <div style={cell('Batch Run', 'Playwright + MCP', true, '#a7f3d0', C.emeraldBg)}>
            <div style={{ fontSize: 12, fontWeight: 700, color: C.slate }}>Batch Run</div>
            <div style={{ fontSize: 9, color: C.slate3 }}>Run results → DB</div>
          </div>
        </div>
        <div style={{ marginTop: 8, background: C.bg, border: `1px dashed ${C.emeraldLight}`, borderRadius: 8, padding: '7px 10px', fontSize: 10, color: C.emerald, textAlign: 'center', fontWeight: 600 }}>
          ⚡ AUTO · 🧬 batch-run-failure-triage — DiagnosticWorker, every failed case
        </div>
      </div>

      {/* Cross-phase bridge: stage-triage assigns failure OWNERSHIP;
          precheck-reliability-audit audits precheck TRUST */}
      <div style={{
        flex: '1 1 100%', marginTop: 10, background: '#f5f3ff',
        border: `1px dashed #7c3aed`, borderRadius: 8,
        padding: '7px 10px', fontSize: 10, color: '#7c3aed',
        textAlign: 'center', fontWeight: 600,
      }}>
        🧭 PER ROUND · stage-triage — bridges both phases: diffs DB IntentHints vs runtime
        MCP args, cross-checks census artifacts, and assigns each failure category to
        HARNESS or EXECUTION with an evidence chain before any fix is written
      </div>
      <div style={{
        flex: '1 1 100%', marginTop: 8, background: '#ecfeff',
        border: `1px dashed #0e7490`, borderRadius: 8,
        padding: '7px 10px', fontSize: 10, color: '#0e7490',
        textAlign: 'center', fontWeight: 600,
      }}>
        🛡️ FP-RATE AUTO (every batch) + ON-DEMAND DEEP DIVE · precheck-reliability-audit —
        computes the precheck false-positive rate automatically after each batch
        (UpdateBatchRunStatusToBatchDetailJob), confirms app UI drift with live Playwright
        probes, and decides REGENERATE cases vs FIX the checker before anyone touches either side
      </div>
      <div style={{
        flex: '1 1 100%', marginTop: 8, background: '#f0f9ff',
        border: `1px dashed #0284c7`, borderRadius: 8,
        padding: '7px 10px', fontSize: 10, color: '#0284c7',
        textAlign: 'center', fontWeight: 600,
      }}>
        🌊 ON CONFIRMED DRIFT · wave-pipeline — the regeneration wave loops BACK into the
        harness pipeline: static scan → merge → case generation → ai_output.json → upsert
        import, rebuilding census, routes, and cases against the CURRENT app version
      </div>
    </div>
  );
};

/** Root-cause vs surface-fix comparison strip. */
const RootCauseVsSurface: React.FC = () => {
  const rows: Array<{ symptom: string; surfaceFix: string; rootCause: string; evidence: string }> = [
    {
      symptom: 'Step timeout (30s)',
      surfaceFix: 'Extend to 60s',
      rootCause: 'IntentHint fill-label extractor took the VALUE, not the LABEL',
      evidence: 'decoded TestStepComplete + IntentHints diff vs passing case',
    },
    {
      symptom: 'Page has 0 cases',
      surfaceFix: 'Skip the page',
      rootCause: 'Census locator framework mismatch — 0/21 elements "invisible"',
      evidence: 'element_registry visibility rates + strategy stack inspection',
    },
    {
      symptom: 'Case count 221 → 124',
      surfaceFix: 'Regenerate cases',
      rootCause: 'Gate Check 7 rejected real UI labels (→ ⟳) as "non-English"',
      evidence: 'supervision_report.json replay on pre_supervision_cases.json',
    },
    {
      symptom: "Navigation target 'Dashboard' not found (25/31 cases)",
      surfaceFix: 'Regenerate cases without Dashboard',
      rootCause: 'dealforce page_template ignored target.resolved_url — fell back to label matching on a header with no Dashboard button',
      evidence: 'MCPToolCallInput carried resolved_url=?view=dashboard; template only read semantic_locator.url (stage-triage arg diff)',
    },
  ];
  return (
    <div>
      {rows.map((r, i) => (
        <div key={i} style={{
          display: 'grid', gridTemplateColumns: '1.1fr 0.9fr 1.6fr 1.4fr', gap: 10,
          padding: '10px 12px', fontSize: 11, color: C.slate2, lineHeight: 1.5,
          borderBottom: `1px solid ${C.borderLight}`, alignItems: 'center',
        }}>
          <div>
            <Tag color="volcano" style={{ fontSize: 10, margin: 0 }}>Symptom</Tag>
            <div style={{ marginTop: 3, fontWeight: 600, color: C.slate }}>{r.symptom}</div>
          </div>
          <div style={{ color: C.slate4, textDecoration: 'line-through' }}>{r.surfaceFix}</div>
          <div>
            <Tag color="green" style={{ fontSize: 10, margin: 0 }}>Root Cause</Tag>
            <div style={{ marginTop: 3, fontWeight: 600, color: C.slate }}>{r.rootCause}</div>
          </div>
          <div style={{ fontSize: 10, color: C.slate3 }}>
            <strong style={{ color: C.indigo }}>Evidence:</strong> {r.evidence}
          </div>
        </div>
      ))}
    </div>
  );
};

/** The tab body. */
const DiagnosticSkillsTab: React.FC = () => (
  <div>
    {/* Cardinal rule banner */}
    <div style={{
      background: `linear-gradient(135deg, ${C.redBg}, #fff5f5)`,
      border: `1px solid #fecaca`, borderRadius: 12,
      padding: '14px 18px', marginBottom: 20,
      display: 'flex', alignItems: 'center', gap: 14,
    }}>
      <span style={{ fontSize: 26 }}>⛔</span>
      <div>
        <div style={{ fontSize: 14, fontWeight: 800, color: C.red }}>
          Cardinal Rule — Decode First, Fix Last · 解码优先，修复在后
        </div>
        <div style={{ fontSize: 12, color: C.slate2, marginTop: 2, lineHeight: 1.6 }}>
          NEVER extend a timeout, add a retry, or regenerate cases without decoded step evidence.
          A "Step timeout" means <em>the step did the wrong thing for N seconds</em> — not that N was too small.
          Every fix must cite: DB row + decoded step text + IntentHint field.
        </div>
      </div>
    </div>

    {/* Auto-trigger mechanism banner */}
    <div style={{
      background: `linear-gradient(135deg, ${C.emeraldBg}, #f0fdf4)`,
      border: `1px solid #a7f3d0`, borderRadius: 12,
      padding: '14px 18px', marginBottom: 20,
      display: 'flex', alignItems: 'center', gap: 14,
    }}>
      <span style={{ fontSize: 26 }}>⚡</span>
      <div>
        <div style={{ fontSize: 14, fontWeight: 800, color: C.emerald }}>
          Three Skills Auto-Run, Precheck FP-Rate Auto-Computed, stage-triage Per Round,
          wave-pipeline On Confirmed Drift · 三大技能全自动触发，precheck FP 率自动计算，stage-triage 按轮次运行，wave-pipeline 确认漂移后运行
        </div>
        <div style={{ fontSize: 12, color: C.slate2, marginTop: 2, lineHeight: 1.7 }}>
          The first three skills are wired into the pipeline and the diagnostic worker as
          automatic hooks (2026-09-03): census reliability audit after every Stage 2 census,
          gate over-strictness audit after every Stage 5 gate run, and decode-first failure
          triage for every failed case in DiagnosticWorker. Each hook writes its own report
          artifact — a silent incident like the 97-case gate loss is now flagged in the same
          run, not discovered the next day. The fourth skill — stage-triage — runs per batch
          round (10-case cadence): before fixing anything, it assigns each failure category
          to the harness pipeline or the execution side with an evidence chain, so a fix
          never lands on the wrong side of the boundary. The fifth skill —
          precheck-reliability-audit — now has its headline metric automated too: the
          false-positive rate is computed after EVERY batch by
          UpdateBatchRunStatusToBatchDetailJob (alert at ≥10% FP over ≥5 precheck-passed
          cases), while live-probe deep dives run on demand. The sixth skill —
          wave-pipeline — is the regeneration wave: once drift is confirmed, one wave
          (static scan → merge → case generation → ai_output.json) rebuilds cases against
          the CURRENT app version.
        </div>
      </div>
    </div>

    {/* Phase mapping */}
    <div style={{ ...card, marginBottom: 20 }}>
      <h4 style={{ fontSize: 14, fontWeight: 700, color: C.slate, margin: '0 0 12px 0' }}>
        Where Skills Plug In — Phase Mapping · 技能阶段归属
      </h4>
      <PhaseMap />
      <p style={{ fontSize: 11, color: C.slate3, margin: '10px 0 0 0', lineHeight: 1.6 }}>
        Two skills audit the HARNESS stage (census reliability, gate fairness); one triages
        EXECUTION failures — all triggered automatically at their lifecycle points. Triage
        conclusions flow back into harness fixes — the closed loop that turns incidents into
        gate contracts and regression fixtures.
      </p>
    </div>

    {/* Skill cards: five diagnostics + the freshness gate + the regeneration wave */}
    <h3 style={{ fontSize: 17, fontWeight: 700, color: C.slate, margin: '0 0 12px 0' }}>
      The Five Diagnostic Skills + The Freshness Gate + The Regeneration Wave · 五大诊断技能 + 新鲜度闸门 + 再生成波次
    </h3>
    <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', marginBottom: 20 }}>
      <SkillCard
        icon="🔍"
        name="census-reliability-audit"
        cn="Census 可靠性审计"
        phase="harness"
        color={C.indigo}
        bg={C.indigoBg}
        purpose="Audits census visibility data BEFORE trusting it. The runtime filter drops
          invisible elements — when census itself fails, pages silently lose every case."
        autoHook="Runs after every pipeline Stage 2 runtime_census
          (_72_diagnosis/census_reliability_audit.py) — writes census_reliability_report.json
          and shares ONE rule with the fail-open guard, so the report and the runtime filter
          can never drift apart."
        triggers={[
          'Page visible rate < 20% with ≥ 5 probed elements',
          'A page has 0 cases but > 0 registered elements',
          'form_fields all invisible on a non-AntD app',
        ]}
        steps={[
          'Compute per-page visibility rates — flag < 20% as UNRELIABLE',
          'Check framework match — locator strategy stack vs app framework',
          'Verify modal/wizard recovery — visible_after_interaction records',
          'Cross-check page names vs route inventory (context_missing)',
        ]}
        hardRule="A page with 0 cases but > 0 registered elements is ALWAYS a census incident until proven otherwise."
        incident="DealForce Tailwind app: AntD locators reported 0/21 elements visible on ReferencePage — multi-framework locator stack + <20% reliability guard recovered them."
      />
      <SkillCard
        icon="🕰️"
        name="ontology-freshness-audit"
        cn="Ontology 新鲜度闸门"
        phase="harness"
        color={C.amber}
        bg={C.amberBg}
        purpose="Fails case generation FAST when element_registry has drifted from the
          live app. Diffs the registry against the latest runtime census by
          (page, label) identity — a stale ontology stops at the gate instead of
          generating 200 cases that all fail precheck."
        autoHook="Pipeline stage ontology_audit, immediately BEFORE case generation
          (_35_audit/ontology_freshness_audit.py → ontology_freshness_report.json).
          Drift = (census-unseen + new unregistered) ÷ registry total; above the
          threshold (--ontology-drift-threshold, default 10%, env
          ONTOLOGY_DRIFT_THRESHOLD) the pipeline aborts with the drift list;
          below it, last_seen_census is refreshed on confirmed elements."
        triggers={[
          'Pipeline aborts at stage ontology_audit — read the drift list before retrying',
          'App release shipped between the last census and the next generation',
          'Batch failures cluster on elements the census cannot confirm',
        ]}
        steps={[
          'Diff — registry (page, label) pairs vs census-confirmed pairs',
          'Drift rate — (census-unseen + new unregistered) ÷ registry total',
          'Gate — above threshold: fail fast + drift list; below: refresh last_seen_census + warn',
          'Recover — re-run the census / regenerate via wave-pipeline',
        ]}
        hardRule="Never raise the threshold to pass the gate — a green pipeline on a stale ontology is a red batch run waiting to happen. Fix the registry or re-run the census."
        incident="DealForce 2026-09-03: 206/220 precheck failures traced to a stale registry (Dashboard view removed, '+ New Reference' renamed). Post-mortem audit: 46/105 elements census-unconfirmed = 43.8% drift → gate now fails fast BEFORE generation; 55/110 cases marked stale → --regen-stale-only regenerates only the affected half. The evidence existed before the batch — nothing gated on it."
      />
      <SkillCard
        icon="⚖️"
        name="supervision-gate-audit"
        cn="Supervision Gate 误拒审计"
        phase="harness"
        color={C.indigoLight}
        bg={C.indigoBg}
        purpose="Replays every gate rejection with human judgment. Rejected cases vanish
          from import with only a warn-level trace — silent loss is the default failure mode."
        autoHook="Runs after every pipeline Stage 5 supervision_gate
          (_72_diagnosis/supervision_gate_audit.py) — writes supervision_gate_audit.json and
          logs OVER-STRICT GATE SUSPECTED when one check rejects >25% (or ≥30) of pre-gate
          cases. The 97-case Check 7 incident would have been flagged in-run."
        triggers={[
          'Generated count ≠ imported count (needs explanation, every run)',
          'Gate reports BLOCKED or N rejected cases',
          'A check rejects on encoding properties, not intent',
        ]}
        steps={[
          'Quantify the loss — gate report vs pre_supervision_cases.json',
          'Extract the exact flagged step/field per rejected case',
          'Judge intent vs implementation — symbols are not letters',
          'Replay the check after fix — failure list must shrink to 0',
        ]}
        incident="Check 7 (English-only) rejected 97/221 cases (44%) for quoting real UI labels ('Confirm & Continue →', '⟳ Update Tracker') — letter-category check recovered all 97."
      />
      <SkillCard
        icon="🧬"
        name="batch-run-failure-triage"
        cn="Batch Run 失败分诊"
        phase="execution"
        color={C.emerald}
        bg={C.emeraldBg}
        purpose="Decode-first root cause analysis for failed batch runs: pull DB rows,
          base64-decode scripts, diff IntentHints vs passing cases, classify, rank hypotheses."
        autoHook="Runs for EVERY failed case with NO feature flag: GetAiSuggestionAsync
          (the AI Analysis modal API) auto-attaches FailureTriageService.TriageAsync —
          decodes the failed step's base64 ActualResult, cross-checks the embedded
          IntentHint label and embeds ranked hypotheses into the modal's Triage section.
          DiagnosticWorker Step 1.5 also runs it when the closed-loop flag is on."
        triggers={[
          'Batch run failure rate spikes',
          'Steps report timeout / element-not-found / disabled',
          'Failures cluster on one page (page-level cause)',
        ]}
        steps={[
          'Pull failed runs — group by page prefix (cluster = page cause)',
          'Base64-decode TestScript AND TestStepComplete — divergence is a finding',
          'Extract IntentHints — fill LABEL vs VALUE, resolved_url presence',
          'Classify + rank hypotheses with evidence and contradictions',
        ]}
        hardRule="NEVER propose timeout increases or retries without decoded step evidence."
        incident="DealForce navigate 'timeout': decoded scripts revealed the fill-label extractor took the VALUE instead of the LABEL — fixed in IntentHintLoader, no timeout change."
      />
      <SkillCard
        icon="🧭"
        name="stage-triage"
        cn="阶段归属分诊"
        phase="cross"
        hookMode="manual"
        color="#7c3aed"
        bg="#f5f3ff"
        purpose="Assigns each failure category to HARNESS or EXECUTION before anyone
          writes a fix. The harness generates CORRECT cases; the executor runs correct
          cases CORRECTLY — fixing the wrong side wastes a full round and adds bugs."
        autoHook="Per batch round (10-case cadence): pull failed runs, decode step-level
          ActualResult + MCPToolCallInput, then apply the three-question framework and
          the DB-vs-runtime arg diff. Reusable probes: _analyze_batch_failures.py,
          _check_batch_status.py, _check_dup_vars.py in notes/<project>/harness/."
        triggers={[
          'A batch round finished — triage before the next fix',
          'A failure looks like a harness data issue but the DB data is correct',
          'An element "not found" that census/registry data claims exists',
        ]}
        steps={[
          'Q1 case data — decode TestStepComplete + IntentHints: label/value/parameter sane?',
          'Q2 element visibility — cross-check element_registry/census artifacts + provenance',
          'Q3 cross-case — did other cases succeed on the same page/element?',
          'Arg diff — DB IntentHints vs runtime MCPToolCallInput: corruption = execution side',
        ]}
        hardRule="Never trust a harness artifact without checking its provenance — nav_source 'generic_nav_constant' is template data, not runtime evidence."
        incident="Batch 1015590441296338944: 25/31 failures 'Navigation target Dashboard not found' looked like bad case data, but MCP args carried resolved_url — the dealforce template simply never read it (execution side); 3 more were ValidateLabelConsistency overwriting a correct label with the fill value."
      />
      <SkillCard
        icon="🛡️"
        name="precheck-reliability-audit"
        cn="Precheck 可靠性审计"
        phase="cross"
        hookMode="manual"
        color="#0e7490"
        bg="#ecfeff"
        purpose="Audits the TRUST we place in precheck verdicts. A false positive
          (marked passed, failed at runtime) has two identical-looking causes with
          OPPOSITE fixes: app UI drift (cases stale → regenerate) vs precheck defect
          (checker blind to the failure class → fix the checker)."
        autoHook="FP rate computed AUTOMATICALLY after every batch (2026-09-03:
          UpdateBatchRunStatusToBatchDetailJob → ComputePrecheckAudit — DebugInfo alert at
          ≥10% FP over ≥5 precheck-passed cases). Live-probe deep dives on demand: after
          fixing precheck logic (verify the FP rate dropped), around app releases when the
          UI may have drifted since case generation."
        triggers={[
          'Batch pass-rate contradicts precheck verdicts (92/100 passed, 100/100 failed)',
          'App release shipped between case generation and batch execution',
          'A renamed button / removed view suspected behind element-not-found clusters',
        ]}
        steps={[
          'FP rate — precheck-passed-but-runtime-failed ÷ executed (headline metric)',
          'Classify each false positive — drift pattern vs locator bug vs checker defect',
          'Live probe — headless Playwright: final URL over 5s, visible button inventory, expected-label search',
          'Verdict — regenerate via wave-pipeline (drift confirmed) or fix precheck (elements exist live)',
        ]}
        hardRule="Never conclude 'app changed' from DB alone — a live probe must confirm; and never blame locator strategy before checking the live button inventory."
        incident="2026-09-03 batch 1015607531206090752: 92/100 precheck-passed, 100/100 failed at runtime — precheck only caught exceptions while executors RETURN failure JSON; probes confirmed Dashboard view removed, '+ New Reference' renamed '＋ New Case', wizard now file-upload-first."
      />
      <SkillCard
        icon="🌊"
        name="wave-pipeline"
        cn="一波流工具链（再生成）"
        phase="harness"
        hookMode="manual"
        color="#0284c7"
        bg="#f0f9ff"
        purpose="The AI Native one-wave pipeline: Wave 1 static scan → Wave 3 merge →
          Wave 4 case generation, emitting a standardized ai_output.json for paste into
          the Testing Coworker Project Host. The single sanctioned path for regenerating
          cases against the CURRENT app version."
        autoHook="Invoke when drift is CONFIRMED (precheck-reliability-audit verdict) or
          after an app release: say '用 wave-pipeline skill' / '一波流'. One wave rebuilds
          census, route inventory, and 200+ cases, then re-imports them via upsert —
          never hand-edit stale case rows alongside a refreshed census."
        triggers={[
          'Precheck-reliability-audit verdict: drift confirmed → regenerate',
          'App release shipped between case generation and batch execution',
          'Navigation/route inventory mismatches breaking the semantic audit',
        ]}
        steps={[
          'Wave 1 — static scan: BE/FE probes, route inventory synced to the live app',
          'Wave 3 — merge: ontology + census + IntentHints reconciliation',
          'Wave 4 — case generation: 200+ cases, semantic audit, standardization, precheck',
          'Emit ai_output.json — upsert import (inserted/updated), then batch re-run',
        ]}
        hardRule="Never hand-edit stale case rows after confirmed drift — regenerate through the wave so census, routes, and cases stay consistent."
        incident="2026-09-03 dealforce: Dashboard view removed, buttons renamed (→ ⟳ Update Tracker), wizard flow changed. After syncing route_to_menu.json + static_probe_results.json to the live app, one wave regenerated 220 cases (104 inserted + 107 updated); precheck flipped from 161 '_navigate_menu' NameErrors to passes on the Deals page."
      />
    </div>

    {/* Root cause vs surface fix */}
    <div style={cardAlt}>
      <h4 style={{ fontSize: 14, fontWeight: 700, color: C.slate, margin: '0 0 4px 0' }}>
        Surface Fix vs Root Cause — Three Proven Cases · 表象修复 vs 根因修复
      </h4>
      <div style={{ fontSize: 11, color: C.slate3, marginBottom: 8 }}>
        Every row below was a real incident where the reflex fix (crossed out) would have failed.
      </div>
      <RootCauseVsSurface />
    </div>
  </div>
);

export default DiagnosticSkillsTab;
