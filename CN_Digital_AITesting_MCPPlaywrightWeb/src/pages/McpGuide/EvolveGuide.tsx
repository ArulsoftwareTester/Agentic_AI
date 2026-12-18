import { useState } from 'react';
import styles from './index.module.less';

/* ═══════════════════════════════════════════════════════════════════════════
 *  EvolveGuide.tsx — The Evolution Architecture
 *  
 *  "They heal. We evolve."
 *  
 *  A strategic paradigm shift in test automation:
 *    - Others: Heal — reactive, fixes only the current script
 *    - We: Evolve — proactive, fixes the root cause for ALL scripts
 *
 *  Tabs:
 *    1. Evolve vs Heal — Strategic comparison
 *    2. Infrastructure — DebugInfo / ExecutionTrace / audit_dom / EAD
 *    3. Intent Parser — LLM → StructuredIntent
 *    4. Routing Logic — context + action → executor
 *    5. Template Architecture — 5-level resolution chain + 7 operation patterns
 *    6. Scan Engine — config-driven DOM capture
 *    7. Knowledge Base — DB-first, YAML config fallback
 *
 * ═══════════════════════════════════════════════════════════════════════════ */

// ─── Tab Type ───
type TabKey = 'evolution' | 'infrastructure' | 'intent-parser' | 'routing-logic' | 'template-architecture' | 'scan-engine' | 'knowledge-base' | 'v6-implementation';

const EvolveGuide = () => {
  const [activeTab, setActiveTab] = useState<TabKey>('evolution');

  return (
    <div className={styles.guidePage}>
      {/* ─── Top Navigation ─── */}
      <div className={styles.topNav}>
        <div className={styles.topNavInner}>
          <div className={styles.topNavBrand}>
            <i className="fas fa-dna" style={{ color: '#00a63e' }} />
            Evolution Architecture
          </div>
          <div className={styles.topNavTabs}>
            <button
              className={`${styles.topNavTab} ${activeTab === 'evolution' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('evolution')}
            >
              <i className="fas fa-dna" style={{ marginRight: 6 }} />Evolve vs Heal
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'infrastructure' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('infrastructure')}
            >
              <i className="fas fa-memory" style={{ marginRight: 6 }} />Infrastructure
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'intent-parser' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('intent-parser')}
            >
              <i className="fas fa-brain" style={{ marginRight: 6 }} />Intent Parser
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'routing-logic' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('routing-logic')}
            >
              <i className="fas fa-route" style={{ marginRight: 6 }} />Routing
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'template-architecture' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('template-architecture')}
            >
              <i className="fas fa-layer-group" style={{ marginRight: 6 }} />Templates
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'scan-engine' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('scan-engine')}
            >
              <i className="fas fa-satellite-dish" style={{ marginRight: 6 }} />Scan Engine
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'knowledge-base' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('knowledge-base')}
            >
              <i className="fas fa-database" style={{ marginRight: 6 }} />Knowledge Base
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'v6-implementation' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('v6-implementation')}
            >
              <i className="fas fa-code-branch" style={{ marginRight: 6 }} />V6 &amp; Evolution
            </button>
          </div>
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 0: Evolution vs Heal
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'evolution' && (
        <>
          {/* Hero */}
          <div className={styles.hero} style={{ background: 'linear-gradient(135deg, #0a1628 0%, #1a3a1a 50%, #0d1f0d 100%)' }}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(0,166,62,0.2)', color: '#00a63e' }}>
                <i className="fas fa-dna" /> Strategic Paradigm Shift
              </div>
              <h1>They Heal.<br />We Evolve.</h1>
              <p className={styles.heroDesc}>
                A strategic cognitive leap. <strong>Healing</strong> makes the current test pass.
                <strong> Evolving</strong> makes all future tests pass.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Two Philosophies ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#ff3b30' }}>
                  <i className="fas fa-balance-scale" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Two Failure Handling Philosophies</div>
                  <div className={styles.sectionSubtitle}>Reactive vs Proactive — the fundamental difference</div>
                </div>
              </div>

              {/* Heal Card */}
              <div className={styles.card} style={{ borderLeft: '4px solid #ff3b30' }}>
                <h3 style={{ color: '#ff3b30' }}>
                  <i className="fas fa-band-aid" style={{ marginRight: 8 }} />
                  They: Heal (Reactive)
                </h3>
                <div className={styles.codeBlock} style={{ marginTop: 12, background: '#fff5f5', border: '1px solid #ffccc7' }}>
                  <pre style={{ margin: 0, color: '#ff3b30', fontFamily: 'monospace', fontSize: 13, lineHeight: 1.8, padding: 16 }}>
{`Script fails → Detect failure → Fix current script → Continue → Might fail again`}
                  </pre>
                </div>
                <div style={{ marginTop: 16, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                  <div className={styles.card} style={{ borderLeft: '3px solid #ff3b30', padding: '12px 16px' }}>
                    <div style={{ color: '#ff3b30', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>REACTIVE</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Only acts when something breaks</div>
                  </div>
                  <div className={styles.card} style={{ borderLeft: '3px solid #ff3b30', padding: '12px 16px' }}>
                    <div style={{ color: '#ff3b30', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>SINGLE-USE</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Fixes only the current test case</div>
                  </div>
                  <div className={styles.card} style={{ borderLeft: '3px solid #ff3b30', padding: '12px 16px' }}>
                    <div style={{ color: '#ff3b30', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>NO MEMORY</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Forgets after fix, repeats mistakes</div>
                  </div>
                  <div className={styles.card} style={{ borderLeft: '3px solid #ff3b30', padding: '12px 16px' }}>
                    <div style={{ color: '#ff3b30', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>TREATS SYMPTOMS</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Changes the failing line, not the root cause</div>
                  </div>
                </div>
              </div>

              {/* Evolve Card */}
              <div className={styles.card} style={{ borderLeft: '4px solid #00a63e', marginTop: 16 }}>
                <h3 style={{ color: '#00a63e' }}>
                  <i className="fas fa-dna" style={{ marginRight: 8 }} />
                  We: Evolve (Proactive)
                </h3>
                <div className={styles.codeBlock} style={{ marginTop: 12, background: '#f0fff0', border: '1px solid #b7eb8f' }}>
                  <pre style={{ margin: 0, color: '#00a63e', fontFamily: 'monospace', fontSize: 13, lineHeight: 1.8, padding: 16 }}>
{`Script fails → Capture DOM snapshot → Store in DB → Config upgraded →
ALL related tests benefit next run`}
                  </pre>
                </div>
                <div style={{ marginTop: 16, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                  <div className={styles.card} style={{ borderLeft: '3px solid #00a63e', padding: '12px 16px' }}>
                    <div style={{ color: '#00a63e', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>PROACTIVE</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Failure is an upgrade signal, not a bug</div>
                  </div>
                  <div className={styles.card} style={{ borderLeft: '3px solid #00a63e', padding: '12px 16px' }}>
                    <div style={{ color: '#00a63e', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>EVERLASTING</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Fix one scenario, all tests share the benefit</div>
                  </div>
                  <div className={styles.card} style={{ borderLeft: '3px solid #00a63e', padding: '12px 16px' }}>
                    <div style={{ color: '#00a63e', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>MEMORIZED</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Every failure becomes system knowledge</div>
                  </div>
                  <div className={styles.card} style={{ borderLeft: '3px solid #00a63e', padding: '12px 16px' }}>
                    <div style={{ color: '#00a63e', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>FIXES ROOT</div>
                    <div style={{ fontSize: 13, color: '#666' }}>Changes selector definition, all scripts adapt</div>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Side-by-Side Comparison ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-columns" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>10-Point Comparison</div>
                  <div className={styles.sectionSubtitle}>How the two approaches diverge across key dimensions</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Dimension</th>
                      <th style={{ color: '#ff3b30', width: '35%' }}>Heal (Others)</th>
                      <th style={{ color: '#00a63e', width: '35%' }}>Evolve (Us)</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>On Failure</strong></td>
                      <td style={{ background: '#fff1f0' }}>Fix the current script</td>
                      <td style={{ background: '#f0fff0' }}>Capture snapshot, store in DB</td>
                    </tr>
                    <tr>
                      <td><strong>Scope of Fix</strong></td>
                      <td style={{ background: '#fff1f0' }}>This one test case</td>
                      <td style={{ background: '#f0fff0' }}>All tests using that selector</td>
                    </tr>
                    <tr>
                      <td><strong>Knowledge Retention</strong></td>
                      <td style={{ background: '#fff1f0' }}>None — fix only exists in script</td>
                      <td style={{ background: '#f0fff0' }}>DB + versioned YAML</td>
                    </tr>
                    <tr>
                      <td><strong>Same Problem Next Time</strong></td>
                      <td style={{ background: '#fff1f0' }}>May reoccur</td>
                      <td style={{ background: '#f0fff0' }}>Direct hit, never repeats</td>
                    </tr>
                    <tr>
                      <td><strong>Human Intervention</strong></td>
                      <td style={{ background: '#fff1f0' }}>Every failure needs review</td>
                      <td style={{ background: '#f0fff0' }}>Auto-capture, human only confirms merge</td>
                    </tr>
                    <tr>
                      <td><strong>System Behavior</strong></td>
                      <td style={{ background: '#fff1f0' }}>More scripts = more fragility</td>
                      <td style={{ background: '#f0fff0' }}>More runs = smarter system</td>
                    </tr>
                    <tr>
                      <td><strong>Definition of Failure</strong></td>
                      <td style={{ background: '#fff1f0' }}>Bug, needs fixing</td>
                      <td style={{ background: '#f0fff0' }}>Upgrade signal, needs learning</td>
                    </tr>
                    <tr>
                      <td><strong>Config Management</strong></td>
                      <td style={{ background: '#fff1f0' }}>Scattered in scripts</td>
                      <td style={{ background: '#f0fff0' }}>Centralized, versioned</td>
                    </tr>
                    <tr>
                      <td><strong>Test Stability</strong></td>
                      <td style={{ background: '#fff1f0' }}>Random failures, unpredictable</td>
                      <td style={{ background: '#f0fff0' }}>Converges to stability over time</td>
                    </tr>
                    <tr>
                      <td><strong>Long-term Cost</strong></td>
                      <td style={{ background: '#fff1f0' }}>Linear growth — endless maintenance</td>
                      <td style={{ background: '#f0fff0' }}>Decreasing — fewer problems over time</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 3: Evolution Pipeline ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-project-diagram" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Our Evolution Pipeline</div>
                  <div className={styles.sectionSubtitle}>From failure to permanent system upgrade</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <i className="fas fa-bug" />
                      <div>Every Test Failure</div>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-camera" />
                      <div>Audit DOM Auto-Capture</div>
                      <small>Browser is at target page</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-database" />
                      <div>Write to DB</div>
                      <small>Append-only, permanent, traceable</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-database" />
                      <div>DB Upgrade</div>
                      <small>Auto-store latest DOM discoveries</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-file-code" />
                      <div>DB Record Stored</div>
                      <small>Project + UrlHash + Category</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-check-circle" />
                      <div>All Tests Benefit</div>
                      <small>Shared config for next run</small>
                    </div>
                  </div>
                </div>

                <div className={styles.insightBox + ' ' + styles.insightBoxSuccess} style={{ marginTop: 24 }}>
                  <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>Key Insight: This Is Not "Fixing" — This Is "Learning"</div>
                    Others patch after errors happen. We permanently upgrade system capabilities after every failure.
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 4: Why Others Can't ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#ff3b30' }}>
                  <i className="fas fa-lock" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why Others Can't Do This</div>
                  <div className={styles.sectionSubtitle}>Architecture determines destiny</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Dimension</th>
                      <th style={{ color: '#ff3b30' }}>They Heal</th>
                      <th style={{ color: '#00a63e' }}>We Evolve</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Evolution Logic</strong></td>
                      <td style={{ background: '#fff1f0' }}>In code (hardcoded)</td>
                      <td style={{ background: '#f0fff0' }}>In data flow (dynamic)</td>
                    </tr>
                    <tr>
                      <td><strong>What Gets Fixed</strong></td>
                      <td style={{ background: '#fff1f0' }}>Current script</td>
                      <td style={{ background: '#f0fff0' }}>Platform-wide config</td>
                    </tr>
                    <tr>
                      <td><strong>Value of Each Failure</strong></td>
                      <td style={{ background: '#fff1f0' }}>Must "calculate" every time</td>
                      <td style={{ background: '#f0fff0' }}>One failure benefits everyone</td>
                    </tr>
                    <tr>
                      <td><strong>History</strong></td>
                      <td style={{ background: '#fff1f0' }}>None — no trace of changes</td>
                      <td style={{ background: '#f0fff0' }}>Versioned — every change logged</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card} style={{ background: '#1a1a2f', color: '#fff', marginTop: 16 }}>
                <h3 style={{ color: '#00a63e', marginTop: 0 }}>
                  <i className="fas fa-quote-left" style={{ marginRight: 8 }} />The One-Liner
                </h3>
                <p style={{ fontSize: 18, lineHeight: 1.8, marginLeft: 24 }}>
                  <strong style={{ color: '#fff' }}>They heal.</strong>
                  <strong style={{ color: '#00a63e' }}> We evolve.</strong>
                </p>
                <p style={{ fontSize: 16, lineHeight: 1.8, marginLeft: 24, marginTop: 16, color: '#ccc' }}>
                  Healing makes the current test pass.<br />
                  Evolving makes <strong style={{ color: '#00a63e' }}>all future tests pass.</strong>
                </p>
                <p style={{ fontSize: 16, lineHeight: 1.8, marginLeft: 24, marginTop: 16, color: '#00a63e' }}>
                  <strong>This is our real differentiation.</strong>
                </p>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB: Infrastructure — The Memory Layer
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'infrastructure' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(114,46,209,0.2)', color: '#722ed1' }}>
                <i className="fas fa-memory" /> Long-Term Memory
              </div>
              <h1>Evolution Infrastructure</h1>
              <p className={styles.heroDesc}>
                You cannot evolve without remembering. These four subsystems form the
                <strong> memory layer</strong> that makes proactive evolution possible.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── DebugInfo ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#0066ff' }}>
                  <i className="fas fa-database" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>1. DebugInfo — Structured Error Context</div>
                  <div className={styles.sectionSubtitle}>Every failure writes actionable intelligence, not just a stack trace</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  Traditional test failures produce cryptic stack traces. DebugInfo transforms each failure into a
                  <strong> structured record</strong> with the exact step, the actual vs expected values, and a
                  rule-based fix suggestion. This is the <strong>raw material</strong> that feeds the evolution pipeline.
                </p>
              </div>

              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <i className="fas fa-bolt" /> Step Fails
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-database" /> DebugInfo Write
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-cogs" /> Rule Engine
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-file-alt" /> Analysis Report
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-table" style={{ marginRight: 6, color: '#0066ff' }} /> DebugInfo Entry Schema
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Field</th><th>Purpose</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr><td><code>StepNo</code></td><td>Which step failed</td><td>7</td></tr>
                    <tr><td><code>Severity</code></td><td>Error level (Info / Warn / Error)</td><td>Error (2)</td></tr>
                    <tr><td><code>Category</code></td><td>What type of event</td><td>Execution</td></tr>
                    <tr><td><code>Message</code></td><td>Human-readable summary</td><td>Step 7 execution failed</td></tr>
                    <tr><td><code>ActualValue</code></td><td>The specific error extracted from JSON</td><td>Frontend validation failed for 'Job Post Title'</td></tr>
                    <tr><td><code>Detail</code></td><td>Action + generated script</td><td>Action: Enter 'HQ Job'... Script: await page.fill(...)</td></tr>
                    <tr><td><code>Suggestion</code></td><td>Rule-based fix suggestion</td><td>Review the step action and check MCP tool output</td></tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#ff9500' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The DebugInfo Write Failure Trap</div>
                  If the DebugInfo save itself fails (e.g., EF Core column overflow), the outer exception masks it
                  with "An error occurred while saving the entity changes." The DebugInfo is lost — making a real
                  failure look like a monitoring gap. All string fields are truncated to DB column limits to prevent this.
                </div>
              </div>
            </div>

            {/* ─── ExecutionTrace ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#13c2c2' }}>
                  <i className="fas fa-route" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>2. ExecutionTrace — Step-Level Journey Log</div>
                  <div className={styles.sectionSubtitle}>Full observability: every step, every phase, every run</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  ExecutionTraceEntity records the <strong>complete lifecycle</strong> of each test step:
                  standardize → login → execute → cleanup. Each phase has independent try/catch, and phase failures
                  log DebugInfo with <code>runGuid</code> correlation for cross-phase traceability.
                </p>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Capability</th><th>How It Works</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Step-level tracing</strong></td>
                      <td>ExecutionTraceEntity records status, duration, and result JSON for every step</td>
                    </tr>
                    <tr>
                      <td><strong>FailureContext propagation</strong></td>
                      <td><code>PreviousFailedSteps</code> enriches LLM context — the AI sees what went wrong before</td>
                    </tr>
                    <tr>
                      <td><strong>Multi-point DebugInfo</strong></td>
                      <td>Pre-exec, post-exec, and failure writes — three chances to capture state</td>
                    </tr>
                    <tr>
                      <td><strong>Phase isolation</strong></td>
                      <td>Standardize / Login / Step / Cleanup — each phase fails independently without losing data</td>
                    </tr>
                    <tr>
                      <td><strong>runGuid correlation</strong></td>
                      <td>All traces and DebugInfo entries share the same <code>runGuid</code> for end-to-end debugging</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── audit_dom ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#ff9500' }}>
                  <i className="fas fa-search" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>3. audit_dom — DOM State Forensics</div>
                  <div className={styles.sectionSubtitle}>Lightweight diagnosis vs full forensics — always on, zero instrumentation</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  When a step fails, you need to know <strong>what the page looked like at that exact moment</strong>.
                  <code> audit_dom</code> captures the DOM state automatically — no project-specific instrumentation needed.
                  It runs in two modes: a lightweight summary for every step, and a full forensic capture on failure.
                </p>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Mode</th><th>Size</th><th>When</th><th>Content</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>summary</strong></td>
                      <td>&lt;2KB</td>
                      <td>Every step (fast diagnosis)</td>
                      <td>URL, title, visible text snippets, element count</td>
                    </tr>
                    <tr>
                      <td><strong>full</strong></td>
                      <td>~50KB</td>
                      <td>Auto-trigger on failure</td>
                      <td>Full DOM HTML, all selectors, computed styles</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Failure Forensics Built-in</div>
                  <code>audit_dom(full)</code> auto-triggers on failure, capturing DOM state for offline analysis.
                  Combined with DebugInfo, this gives you a complete post-mortem without adding any code to the test script.
                </div>
              </div>
            </div>

            {/* ─── EAD (Execution Audit Data) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>4. EAD — Execution Audit Data</div>
                  <div className={styles.sectionSubtitle}>The bridge between raw execution and structured knowledge</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  EAD (Execution Audit Data) is the <strong>aggregation layer</strong> that connects DebugInfo,
                  ExecutionTrace, and audit_dom into a unified queryable record. When a failure pattern repeats
                  across runs, EAD surfaces it — triggering a configuration upgrade rather than another one-off fix.
                </p>
              </div>

              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-database" /> DebugInfo
                    </div>
                    <div className={styles.flowArrow}>+</div>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-route" /> ExecutionTrace
                    </div>
                    <div className={styles.flowArrow}>+</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-search" /> audit_dom
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-shield-alt" /> EAD Record
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Analysis Layer</th><th>Input</th><th>Output</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>What Failed</strong></td>
                      <td>DebugInfo Error entries</td>
                      <td>Exact error message + failing step</td>
                    </tr>
                    <tr>
                      <td><strong>Why It Failed</strong></td>
                      <td>DebugInfo Detail + DiagnoseScript()</td>
                      <td>Action + generated script + actual DOM state</td>
                    </tr>
                    <tr>
                      <td><strong>Full Context</strong></td>
                      <td>DebugInfo all entries</td>
                      <td>Complete step-by-step execution narrative</td>
                    </tr>
                    <tr>
                      <td><strong>How To Fix</strong></td>
                      <td>DebugInfo Suggestion + rule engine</td>
                      <td>Actionable fix recommendation</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Why This Matters ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-dna" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why This Infrastructure Enables Evolution</div>
                  <div className={styles.sectionSubtitle}>Without memory, there is no evolution — only repetition</div>
                </div>
              </div>

              <div className={styles.card} style={{ background: '#1a1a2f', color: '#fff' }}>
                <p style={{ fontSize: 16, lineHeight: 1.8 }}>
                  <i className="fas fa-lightbulb" style={{ color: '#ff9500', marginRight: 12, fontSize: 20 }} />
                  Traditional test frameworks <strong style={{ color: '#ff3b30' }}>forget</strong> after each run.<br />
                  Our infrastructure <strong style={{ color: '#00a63e' }}>remembers</strong> — and that memory
                  is what allows the system to recognize patterns, upgrade configurations, and prevent the
                  same failure from ever happening again.
                </p>
                <div style={{ marginTop: 20, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
                  <div style={{ borderLeft: '3px solid #ff3b30', padding: '8px 16px' }}>
                    <div style={{ color: '#ff3b30', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>WITHOUT MEMORY</div>
                    <div style={{ fontSize: 13, color: '#999' }}>Same selector breaks → manual fix → breaks again next month</div>
                  </div>
                  <div style={{ borderLeft: '3px solid #00a63e', padding: '8px 16px' }}>
                    <div style={{ color: '#00a63e', fontWeight: 'bold', fontSize: 12, marginBottom: 4 }}>WITH MEMORY</div>
                    <div style={{ fontSize: 13, color: '#999' }}>Same selector breaks → audit_dom captures it → config upgraded → never breaks again</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 1: Intent Parser
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'intent-parser' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-brain" /> LLM Output → StructuredIntent
              </div>
              <h1>Intent Parser</h1>
              <p className={styles.heroDesc}>
                The entry point of the entire execution pipeline.
                Transforms <strong>natural language</strong> from LLM into <strong>structured JSON</strong>.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#1890ff' }}>
                  <i className="fas fa-cogs" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Core Problem</div>
                  <div className={styles.sectionSubtitle}>nl_tools_registry.py — the public API</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ lineHeight: 1.8, marginBottom: 16 }}>
                  When AI says <em>"click the Submit button"</em>, the system needs to translate this
                  into a concrete DOM operation. Different pages have different buttons — a hardcoded
                  approach breaks every time the UI changes.
                </p>
                <p style={{ lineHeight: 1.8, marginBottom: 16 }}>
                  <strong>Intent Parser</strong> solves this by being the single entry point that converts
                  LLM natural language into a <strong>StructuredIntent</strong> — a normalized JSON that
                  carries action, target, context, and project information.
                </p>

                <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                  <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>Why It Matters</div>
                    Without this layer, every executor (page/form/table) would need its own LLM integration.
                    This centralizes the translation so executors stay pure and focused on their domain.
                  </div>
                </div>
              </div>
            </div>

            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-code" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Key Functions</div>
                  <div className={styles.sectionSubtitle}>The two public APIs in nl_tools_registry.py</div>
                </div>
              </div>

              <div className={styles.card}>
                <h3>1. parse_step_to_intent()</h3>
                <p>Entry point: LLM text → StructuredIntent JSON</p>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0 }}>{`parse_step_to_intent(step_description: str, project: str) → StructuredIntent`}</pre>
                </div>
                <p style={{ marginTop: 12, fontSize: 13, color: '#666' }}>
                  Takes the natural language step description (e.g., "Enter john@example.com in the Email field")
                  and the project name (e.g., "intune"), returns a structured intent object.
                </p>
              </div>

              <div className={styles.card}>
                <h3>2. build_sample_code()</h3>
                <p>Routes intent to executor and generates Python code (base64)</p>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0 }}>{`build_sample_code(intent_json: str, project: str) → base64_encoded_python`}</pre>
                </div>
                <p style={{ marginTop: 12, fontSize: 13, color: '#666' }}>
                  Takes the structured intent, determines which executor (page/form/table) should handle it,
                  loads the corresponding template, and returns base64-encoded Python code ready for execution.
                </p>
              </div>
            </div>

            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>StructuredIntent Schema</div>
                  <div className={styles.sectionSubtitle}>The normalized JSON contract between LLM and executors</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0, color: '#95de64' }}>{`{
  "action": "fill",        // click | fill | select | submit | verify | wait | navigate
  "target": {
    "type": "input",       // button | input | dropdown | menu_item | radio | ...
    "value": "john@example.com",
    "semantic_locator": { "label": "Email", "placeholder": "Enter email" }
  },
  "context": "form",       // form | table | page | modal | menu | navigation
  "project": "intune",     // intune | oneforma | flow | wcx
  "menu_path": "Users > New user"
}`}</pre>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 2: Routing Logic
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'routing-logic' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-route" /> Context + Action → Executor
              </div>
              <h1>Routing Logic</h1>
              <p className={styles.heroDesc}>
                The <code>build_sample_code()</code> routes <strong>StructuredIntent</strong> to the
                correct <strong>Executor Template</strong> based on context and action type.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#1890ff' }}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Routing Decision Tree</div>
                  <div className={styles.sectionSubtitle}>How context + action determines the executor</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0, color: '#fff' }}>{`context="table"  → TableExecutor
context="form"  → FormExecutor
context="page/menu/navigation":
  ├─ action="select" + type ∈ (dropdown, menu_item, ...) → FormExecutor
  ├─ action="click" + has_value → FormExecutor (search scenario)
  └─ otherwise → PageExecutor
context="modal":
  ├─ action ∈ (click, submit, toggle, verify, fill, select, clear) → FormExecutor
  └─ otherwise → PageExecutor`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#ff9500' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>P2-FixRoute & P3-FixClickFill</div>
                  <ol style={{ margin: '8px 0 0 20px', lineHeight: 2 }}>
                    <li><strong>P2-FixRoute</strong>: select action with dropdown/menu_item → FormExecutor</li>
                    <li><strong>P3-FixClickFill</strong>: click+value (search scenario) → FormExecutor</li>
                  </ol>
                </div>
              </div>
            </div>

            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-globe" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Project-Specific Executors</div>
                  <div className={styles.sectionSubtitle}>Each platform has its own executor variants</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Project</th><th>FormExecutor</th><th>TableExecutor</th><th>PageExecutor</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>intune</strong></td>
                      <td>intune_form_executor</td>
                      <td>intune_table_executor</td>
                      <td>intune_page_executor</td>
                    </tr>
                    <tr>
                      <td><strong>wcx</strong></td>
                      <td colSpan={3}><em>shares Intune executors</em></td>
                    </tr>
                    <tr>
                      <td><strong>oneforma</strong></td>
                      <td>oneforma_form_executor</td>
                      <td>oneforma_table_executor</td>
                      <td>oneforma_page_executor</td>
                    </tr>
                    <tr>
                      <td><strong>flow</strong></td>
                      <td>flow_form_executor</td>
                      <td>flow_table_executor</td>
                      <td>flow_page_executor</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-question-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why Context, Not Page Name</div>
                  <div className={styles.sectionSubtitle}>Executor is chosen by what you operate on, not which page you're on</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ lineHeight: 1.8 }}>
                  A "Users" page might have both a <strong>form</strong> (create user form) and a <strong>table</strong>
                  (user list). The same action "fill in the name field" should route to FormExecutor regardless of
                  whether you're on the create page or the edit page.
                </p>
                <p style={{ lineHeight: 1.8, marginTop: 12 }}>
                  This is why we use <strong>context</strong> (form/table/page) as the primary routing dimension,
                  not the page URL or page name.
                </p>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 3: Template Architecture
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'template-architecture' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-layer-group" /> Algorithms & Priority
              </div>
              <h1>Template Architecture</h1>
              <p className={styles.heroDesc}>
                How <strong>.py.tpl template files</strong> turn natural language into browser actions —
                with 5-level locator fallback chains and 7 operation patterns.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── The Core Problem ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#1890ff' }}>
                  <i className="fas fa-question-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Core Problem</div>
                  <div className={styles.sectionSubtitle}>Why hardcoded locators don't scale</div>
                </div>
              </div>
              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  When the LLM says <em>"Enter 'HQ Job' into the 'Job Post Title' textbox"</em>, the system needs to
                  find that textbox on the page. But different projects use different UI frameworks (Ant Design,
                  Element Plus, Fluent UI), and the same label can appear in <code>&lt;label&gt;</code>,
                  <code> aria-labelledby</code>, <code>placeholder</code>, or just plain text.
                </p>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333', marginTop: 12 }}>
                  Traditional approach: hardcode a CSS selector per project. Breaks on every UI change.
                  <br />
                  <strong>Our approach:</strong> A 5-level resolution chain that tries semantic strategies first,
                  falling back to more aggressive methods only when needed.
                </p>
              </div>
            </div>

            {/* ─── Executor Trio Comparison ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-table" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Executor Trio: Form / Table / Page</div>
                  <div className={styles.sectionSubtitle}>7-dimension comparison — each owns a UI region</div>
                </div>
              </div>
              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Dimension</th>
                      <th><i className="fas fa-keyboard" style={{ marginRight: 4 }} />FormExecutor</th>
                      <th><i className="fas fa-table" style={{ marginRight: 4 }} />TableExecutor</th>
                      <th><i className="fas fa-window-maximize" style={{ marginRight: 4 }} />PageExecutor</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>context</strong></td>
                      <td><code>form</code></td>
                      <td><code>table</code></td>
                      <td><code>page</code></td>
                    </tr>
                    <tr>
                      <td><strong>UI Region</strong></td>
                      <td>Form fields, inputs, dropdowns, radio buttons</td>
                      <td>Table rows, cells, columns, action menus</td>
                      <td>Page-level buttons, links, icons, tabs, menus</td>
                    </tr>
                    <tr>
                      <td><strong>Verbs</strong></td>
                      <td>fill, select, submit, verify, clear, click</td>
                      <td>click, verify, input, ellipsis, dropdown</td>
                      <td>click, navigate, verify, fill, wait, hover-trigger</td>
                    </tr>
                    <tr>
                      <td><strong>Locator Strategy</strong></td>
                      <td><code>label[for]</code> → <code>aria-labelledby</code> → <code>ant-form-item-label</code> / <code>el-form-item__label</code> → <code>placeholder</code></td>
                      <td><code>column</code> header → <code>row</code> index → cell → <code>_find_clickable_link</code> (a → span → div)</td>
                      <td><code>get_by_role</code> → <code>get_by_label</code> → <code>get_by_text</code> → framework selectors → <code>ICON_SEMANTIC_MAP</code></td>
                    </tr>
                    <tr>
                      <td><strong>UI Frameworks</strong></td>
                      <td>Ant Design, Element Plus, Fluent UI, native HTML</td>
                      <td>ant-table, el-table, pro-list-table</td>
                      <td>ant-btn/menu/modal, el-button/menu/dialog, native</td>
                    </tr>
                    <tr>
                      <td><strong>NVR Integration</strong></td>
                      <td>Submit triggers <code>_click_with_spa_wait</code></td>
                      <td>Link click triggers <code>_click_with_spa_wait</code> + row/table/page fallback search</td>
                      <td>All clicks trigger <code>_click_with_spa_wait</code> + hover-trigger for hidden icons</td>
                    </tr>
                    <tr>
                      <td><strong>File</strong></td>
                      <td><code>form_template.py.tpl</code></td>
                      <td><code>table_template.py.tpl</code></td>
                      <td><code>page_template.py.tpl</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Resolution Chain ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Resolution Chain: 5-Level Locator Fallback</div>
                  <div className={styles.sectionSubtitle}>The algorithm that makes self-healing possible</div>
                </div>
              </div>
              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-tag" /> Priority 1: label[for]
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div style={{ fontSize: 12, color: '#6b7280', maxWidth: 200 }}>
                      Find &lt;label for="id"&gt;, use #id to locate input directly
                    </div>
                  </div>
                  <div className={styles.flowArrowDown}>↓ fallback</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-universal-access" /> Priority 2: aria-labelledby
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div style={{ fontSize: 12, color: '#6b7280', maxWidth: 200 }}>
                      Input has aria-labelledby attr, reverse-lookup label text
                    </div>
                  </div>
                  <div className={styles.flowArrowDown}>↓ fallback</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-font" /> Priority 3: placeholder
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div style={{ fontSize: 12, color: '#6b7280', maxWidth: 200 }}>
                      page.get_by_placeholder() — works for search boxes, etc.
                    </div>
                  </div>
                  <div className={styles.flowArrowDown}>↓ fallback</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-search" /> Priority 4: get_by_text → form-item
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div style={{ fontSize: 12, color: '#6b7280', maxWidth: 200 }}>
                      Find visible text, walk up to el-form-item / ant-form-item, find input inside
                    </div>
                  </div>
                  <div className={styles.flowArrowDown}>↓ fallback</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <i className="fas fa-exclamation-triangle" /> Priority 5: div:has-text
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div style={{ fontSize: 12, color: '#6b7280', maxWidth: 200 }}>
                      Last resort — search div containing text, find input in ancestor
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code" style={{ marginRight: 6, color: '#722ed1' }} /> Execution Sample: Resolution Chain in Action
                </div>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0, color: '#95de64', fontSize: 12, lineHeight: 1.8 }}>{`# AI receives: "Enter 'HQ Job' into the 'Job Post Title' textbox"

# Level 1: label[for] — Direct & fastest
label = page.locator("label:has-text('Job Post Title')")
for_attr = await label.get_attribute("for")  # e.g., "jobTitle"
input = page.locator(f"#{for_attr}")         # Direct hit!

# Level 2: aria-labelledby — Accessibility standard
# (only if Level 1 fails)
input = page.locator("input[aria-labelledby]")
labelledby = await input.get_attribute("aria-labelledby")
label = page.locator(f"#{labelledby}")
# Check if label text matches "Job Post Title"

# Level 3: placeholder — Search boxes, standalone inputs
input = page.get_by_placeholder("Job Post Title")

# Level 4: get_by_text → form-item — Walk the DOM
text_el = page.get_by_text("Job Post Title", exact=False)
form_item = text_el.locator("xpath=ancestor::div[contains(@class,'form-item')]")
input = form_item.locator("input, textarea, select").first

# Level 5: div:has-text — Last resort
container = page.locator("div:has-text('Job Post Title')")
input = container.locator("input").first`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why 5 Levels?</div>
                  No single locator strategy works for 100% of UI frameworks. By cascading from
                  semantic (label, aria) to structural (form-item, div), we cover Ant Design,
                  Element Plus, Fluent UI, and native HTML — all without hardcoded CSS paths.
                </div>
              </div>
            </div>

            {/* ─── 7 Operation Patterns ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#fa8c16' }}>
                  <i className="fas fa-stream" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>7 Operation Patterns (P1–P7)</div>
                  <div className={styles.sectionSubtitle}>From 200+ test cases to 7 reusable patterns</div>
                </div>
              </div>
              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  A project may have 200+ test cases. Enumerating each case's steps in YAML is unsustainable.
                  With 7 operation patterns, the LLM can derive the correct intent for <strong>any</strong> case
                  by matching NL keywords to patterns. New cases require zero YAML changes.
                </p>
              </div>
              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>ID</th><th>Pattern</th><th>Trigger (NL keyword)</th><th>Executor</th><th>Intent Template</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>P1</strong></td>
                      <td>Multi-level navigation</td>
                      <td>"Navigate to X → Y → Z"</td>
                      <td>PageExecutor</td>
                      <td><code>action:navigate, target.type:menu_item, target.semantic_locator.label:"X→Y→Z"</code></td>
                    </tr>
                    <tr>
                      <td><strong>P2</strong></td>
                      <td>Command bar button click</td>
                      <td>"Click Create / Add / Delete"</td>
                      <td>PageExecutor</td>
                      <td><code>action:click, target.type:button, target.semantic_locator.label:"Create"</code></td>
                    </tr>
                    <tr>
                      <td><strong>P3</strong></td>
                      <td>Wizard entry selection</td>
                      <td>"Select Platform / Template / Card"</td>
                      <td>FormExecutor</td>
                      <td><code>action:select, target.type:dropdown, target.semantic_locator.label:"Platform"</code></td>
                    </tr>
                    <tr>
                      <td><strong>P4</strong></td>
                      <td>Form fill</td>
                      <td>"Enter X in Y" / "Set X = Y"</td>
                      <td>FormExecutor</td>
                      <td><code>action:fill, target.type:input, target.semantic_locator.label:"Y", target.value:"X"</code></td>
                    </tr>
                    <tr>
                      <td><strong>P5</strong></td>
                      <td>Wizard step navigation</td>
                      <td>"Click Next / Review + Create"</td>
                      <td>FormExecutor</td>
                      <td><code>action:click, target.type:button, target.semantic_locator.label:"Next"</code></td>
                    </tr>
                    <tr>
                      <td><strong>P6</strong></td>
                      <td>Assignment operation</td>
                      <td>"Assign X group"</td>
                      <td>FormExecutor</td>
                      <td><code>action:fill + select (combo), target.type:input+dropdown</code></td>
                    </tr>
                    <tr>
                      <td><strong>P7</strong></td>
                      <td>Final submit</td>
                      <td>"Click Create / Save / Submit"</td>
                      <td>PageExecutor</td>
                      <td><code>action:click, target.type:button, target.semantic_locator.label:"Create"</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#52c41a' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why Patterns, Not Cases?</div>
                  7 patterns × 3 executors = covers virtually any test case. The LLM matches NL keywords
                  to patterns, derives the StructuredIntent, and the executor handles the rest. Adding a
                  new test case requires <strong>zero code changes</strong> — only if a new UI pattern emerges
                  do we add a P8.
                </div>
              </div>
            </div>

            {/* ─── Template File Structure ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#1890ff' }}>
                  <i className="fas fa-file-code" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Template File Structure</div>
                  <div className={styles.sectionSubtitle}>projects/{'{project}'}/templates/*.py.tpl</div>
                </div>
              </div>
              <div className={styles.card}>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0, color: '#95de64' }}>{`src/mcp_server/projects/
├── intune/templates/
│   ├── page_template.py.tpl     # PageExecutor — click/navigate/verify
│   ├── form_template.py.tpl     # FormExecutor — fill/select/submit
│   └── table_template.py.tpl    # TableExecutor — row/cell operations
├── oneforma/templates/
│   ├── page_template.py.tpl
│   ├── form_template.py.tpl
│   └── table_template.py.tpl
└── flow/templates/
    ├── page_template.py.tpl
    ├── form_template.py.tpl
    └── table_template.py.tpl`}</pre>
                </div>
              </div>
              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key: Context, Not Page Name</div>
                  Executor is chosen based on <strong>what you're operating on</strong>, not which page you're on.
                  Step 6's icon click uses PageExecutor because the icon is a page-level element,
                  even though we arrived via a table link click.
                </div>
              </div>
            </div>

            {/* ─── Template Execution Flow ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-exchange-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Template Execution Flow</div>
                  <div className={styles.sectionSubtitle}>How a template becomes a browser action</div>
                </div>
              </div>
              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-brain" />
                      <div>LLM Output</div>
                      <small>"Enter 'HQ Job' in 'Job Post Title'"</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-random" />
                      <div>Intent Parser</div>
                      <small>parse_step_to_intent() → StructuredIntent JSON</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-route" />
                      <div>Router</div>
                      <small>context="form" + action="fill" → FormExecutor</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-file-code" />
                      <div>Template Loaded</div>
                      <small>form_template.py.tpl → action_codegen_build()</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-code" />
                      <div>Python Executed</div>
                      <small>5-level resolution chain → page.fill() in browser</small>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 4: Scan Engine
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'scan-engine' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-satellite-dish" /> DOM Snapshot
              </div>
              <h1>ScanEngine</h1>
              <p className={styles.heroDesc}>
                Solves the core automation pain point: translating "click the Save button"
                into an actual DOM operation — without hardcoding selectors.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#1890ff' }}>
                  <i className="fas fa-question-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Core Problem</div>
                  <div className={styles.sectionSubtitle}>Why hardcoded scanning doesn't scale</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ lineHeight: 1.8, marginBottom: 16 }}>
                  Natural language in test scripts ("click the Create button") needs to be translated into
                  actual page operations. But "Create button" looks completely different across projects and pages.
                </p>
                <p style={{ lineHeight: 1.8, marginBottom: 16 }}>
                  The traditional approach: write JavaScript for each scenario and hardcode it in
                  <code>playwright_tools.py</code>. Before ScanEngine, there were <strong>11 hardcoded scan blocks</strong>.
                  Adding a new project meant copy-pasting and modifying all of them.
                </p>
                <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                  <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#ff4d4f' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>The Mess</div>
                    11 hardcoded blocks × N projects = unmaintainable sprawl.
                    Every UI change required hunting through every hardcoded block.
                  </div>
                </div>
              </div>
            </div>

            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-lightbulb" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The ScanEngine Solution</div>
                  <div className={styles.sectionSubtitle}>Config-driven DOM scanning — the "how to scan" in YAML, the "how to run" in the engine</div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ lineHeight: 1.8, marginBottom: 16 }}>
                  <strong>ScanEngine</strong> separates <em>what to scan</em> (YAML config) from
                  <em> how to execute</em> (generic engine).
                </div>

                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-play-circle" />
                      <div>User calls</div>
                      <small>ScanEngine(project="flow")</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-file-code" />
                      <div>Load scan_profiles/flow.yaml</div>
                      <small>Configuration-driven</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-code" />
                      <div>generate_scan_js()</div>
                      <small>Dynamic JS code generation</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-desktop" />
                      <div>page.evaluate(js_code)</div>
                      <small>Execute in browser context</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-list" />
                      <div>Return structured data</div>
                      <small>Button list, table rows, iframe content</small>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#ff4d4f' }}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>JS Safety Validation</div>
                  <div className={styles.sectionSubtitle}>Blacklist + Whitelist — no arbitrary code execution</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ lineHeight: 1.8, marginBottom: 16 }}>
                  Since ScanEngine generates JavaScript that runs in the browser via <code>page.evaluate()</code>,
                  we need strict validation to prevent injection attacks or unintended side effects.
                </p>

                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Stage</th><th>What it checks</th><th>Blocked</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Blacklist</strong></td>
                      <td>Dangerous patterns</td>
                      <td style={{ background: '#fff1f0' }}>eval(), Function(), fetch(), XMLHttpRequest, document.cookie, localStorage, window.location</td>
                    </tr>
                    <tr>
                      <td><strong>Whitelist</strong></td>
                      <td>Safe patterns only</td>
                      <td style={{ background: '#f0fff0' }}>el.\w+, style.\w+, bg.\w+, idx, ===|!==|&amp;&amp;|\|\||!|(|)</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 6: Knowledge Base — DB + Existing Config
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'knowledge-base' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(0,166,62,0.2)', color: '#00a63e' }}>
                <i className="fas fa-database" /> Single Source of Truth
              </div>
              <h1>Knowledge Base</h1>
              <p className={styles.heroDesc}>
                The database is the source of truth. YAML config seeds the initial knowledge —
                runtime failures upgrade the DB, and all future runs read from it.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── The Core Problem ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#1890ff' }}>
                  <i className="fas fa-question-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Core Problem</div>
                  <div className={styles.sectionSubtitle}>YAML config alone can't learn from failures</div>
                </div>
              </div>
              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  YAML config files (<code>scan_profiles/*.yaml</code>) contain the initial project knowledge:
                  sidebar items, operation patterns, locator priorities, pitfalls. This is great for onboarding —
                  but it's <strong>static</strong>. When a test fails because the DOM changed, the YAML doesn't
                  update itself. Someone has to manually edit it.
                </p>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333', marginTop: 12 }}>
                  <strong>Our approach:</strong> Use the DB as the living knowledge base. YAML seeds the initial
                  config. When <code>audit_dom</code> captures a new DOM state at runtime, it's stored in the DB.
                  The next run reads from the DB first — if a record exists, it uses the upgraded knowledge;
                  if not, it falls back to the YAML config.
                </p>
              </div>
            </div>

            {/* ─── Architecture: DB + Config ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-layer-group" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architecture: DB-First, Config-Fallback</div>
                  <div className={styles.sectionSubtitle}>Two layers, one source of truth</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-file-alt" />
                      <div>YAML Config (seed)</div>
                      <small>scan_profiles/project.yaml</small>
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-database" />
                      <div>DB (living)</div>
                      <small>AuditDomRecordEntity</small>
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-cogs" />
                      <div>Runtime</div>
                      <small>Reads DB first, YAML fallback</small>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Layer</th><th>Role</th><th>When Updated</th><th>Who Updates</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>YAML Config</strong></td>
                      <td>Initial seed — onboarding knowledge (patterns, locators, pitfalls)</td>
                      <td>During project onboarding (Phase 1-5)</td>
                      <td>Developer (manual)</td>
                    </tr>
                    <tr>
                      <td><strong>Database</strong></td>
                      <td>Living knowledge — DOM snapshots, selector upgrades, failure patterns</td>
                      <td>Automatically, after each test run</td>
                      <td>System (audit_dom → DB write)</td>
                    </tr>
                    <tr>
                      <td><strong>Runtime</strong></td>
                      <td>Consumer — reads DB first, falls back to YAML if no record</td>
                      <td>Every test execution</td>
                      <td>PlaywrightManager / ScanEngine</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why DB-First?</div>
                  YAML is version-controlled and human-readable — perfect for the initial seed.
                  DB is queryable and updatable at runtime — perfect for living knowledge.
                  By reading DB first, the system always uses the <strong>latest learned state</strong>,
                  even if the YAML hasn't been updated in months.
                </div>
              </div>
            </div>

            {/* ─── Failure → Upgrade Flow ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#ff3b30' }}>
                  <i className="fas fa-bolt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Failure → DB Upgrade Flow</div>
                  <div className={styles.sectionSubtitle}>How a single failure upgrades all future runs</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <i className="fas fa-bolt" />
                      <div>Step Fails</div>
                      <small>Selector / element not found</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-satellite-dish" />
                      <div>audit_dom(full) Captures DOM</div>
                      <small>Full HTML + selectors + computed styles</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-cloud-upload-alt" />
                      <div>POST /api/audit_dom</div>
                      <small>Send snapshot to C# backend</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-database" />
                      <div>AuditDomRecordService.TryInsertAsync()</div>
                      <small>Dedup: Project + UrlHash + Category</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-check-double" />
                      <div>Next Run Reads from DB</div>
                      <small>All tests benefit automatically</small>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Deduplication Strategy ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#fa8c16' }}>
                  <i className="fas fa-fingerprint" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Deduplication: Project + UrlHash + Category</div>
                  <div className={styles.sectionSubtitle}>Same DOM → one record, regardless of which run captured it</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Field</th><th>Purpose</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr><td><code>Project</code></td><td>Which project this DOM belongs to</td><td>intune, oneforma, flow</td></tr>
                    <tr><td><code>UrlHash</code></td><td>Hash of the page URL — identifies the page</td><td>SHA256("https://...")</td></tr>
                    <tr><td><code>Category</code></td><td>What type of element was captured</td><td>button, table, form, iframe</td></tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#ff9500' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why Not RunGuid?</div>
                  RunGuid identifies a specific test execution. But DOM content is the same regardless of which run
                  captured it. By deduplicating on <strong>Project + UrlHash + Category</strong>, we avoid storing
                  50 identical snapshots of the same page — one record per unique page state is enough.
                </div>
              </div>
            </div>

            {/* ─── One-Time DB Migration Merge ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#13c2c2' }}>
                  <i className="fas fa-code-branch" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>One-Time Merge: YAML → DB Migration</div>
                  <div className={styles.sectionSubtitle}>When migrating from config-only to DB-first, merge existing YAML into DB</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  If you're migrating from a config-only system to DB-first, you need a <strong>one-time merge</strong>:
                  read all YAML configs, insert them as initial DB records. After migration, the YAML files become
                  read-only fallbacks — the DB is the source of truth.
                </p>
              </div>

              <div className={styles.card}>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0, color: '#95de64', fontSize: 12, lineHeight: 1.8 }}>{`# One-time migration script (run once per project)
# Merges YAML config into DB as initial records

for project in ["intune", "oneforma", "flow"]:
    yaml_config = load_yaml(f"scan_profiles/{project}.yaml")

    for item in yaml_config.get("sidebar_items", []):
        AuditDomRecordService.TryInsertAsync(
            Project=project,
            UrlHash=hash(item["url"]),
            Category="menu_item",
            Content=item,               # Full YAML entry
            Source="yaml_migration",    # Traceability
        )

    for pattern in yaml_config.get("operation_patterns", []):
        AuditDomRecordService.TryInsertAsync(
            Project=project,
            UrlHash=hash(pattern["trigger"]),
            Category="operation_pattern",
            Content=pattern,
            Source="yaml_migration",
        )

# After migration: runtime reads DB first, YAML is fallback only`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>TryInsert = Idempotent</div>
                  <code>TryInsertAsync</code> uses <strong>Project + UrlHash + Category</strong> for deduplication.
                  Running the migration script multiple times is safe — existing records are skipped, only new
                  entries are inserted. This makes the migration <strong>idempotent and rerunnable</strong>.
                </div>
              </div>
            </div>

            {/* ─── Key Insight ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#00a63e' }}>
                  <i className="fas fa-dna" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Key Insight: Failures Are Upgrades</div>
                  <div className={styles.sectionSubtitle}>Every failure is a learning opportunity</div>
                </div>
              </div>

              <div className={styles.card} style={{ background: '#1a1a2f', color: '#fff' }}>
                <p style={{ fontSize: 16, lineHeight: 1.8 }}>
                  <i className="fas fa-dna" style={{ color: '#ff3b30', marginRight: 12, fontSize: 20 }} />
                  Others' failure = bug, needs fixing.<br />
                  <strong style={{ color: '#00a63e' }}>Our failure = signal, needs learning.</strong>
                </p>
                <p style={{ fontSize: 16, lineHeight: 1.8, marginTop: 16 }}>
                  <i className="fas fa-dna" style={{ color: '#ff3b30', marginRight: 12, fontSize: 20 }} />
                  Others fix one test, one test benefits.<br />
                  We store one DOM snapshot in the DB, <strong style={{ color: '#00a63e' }}>all future tests benefit automatically.</strong>
                </p>
              </div>
            </div>
          </div>
        </>
      )}
      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 7: V6 Implementation & Evolution Path
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'v6-implementation' && (
        <>
          <div className={styles.hero} style={{ background: 'linear-gradient(135deg, #0a1628 0%, #1a2a4f 50%, #0d1f3a 100%)' }}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(0,102,255,0.2)', color: '#0066ff' }}>
                <i className="fas fa-code-branch" /> Stability First, Then Architecture
              </div>
              <h1>V6 Implementation &amp; V6→V7 Evolution</h1>
              <p className={styles.heroDesc}>
                V6 is <strong>surgical stability</strong> — 10 phases (P0-P9) that cut the worst hotspots
                without adding new architecture. V7 is the <strong>new shared_actions/ layer</strong> built
                on top of V6's solid foundation. This tab documents both.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: V6 Implementation Phases (P0-P9) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#0066ff' }}>
                  <i className="fas fa-list-ol" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Section 1: V6 Implementation Phases (P0–P9)</div>
                  <div className={styles.sectionSubtitle}>10 surgical cuts — each phase targets one specific stability hotspot</div>
                </div>
              </div>

              <div className={styles.card} style={{ background: '#1a1a2f', color: '#fff' }}>
                <p style={{ fontSize: 15, lineHeight: 1.8, marginBottom: 0 }}>
                  <i className="fas fa-bullseye" style={{ color: '#0066ff', marginRight: 10 }} />
                  <strong style={{ color: '#0066ff' }}>V6 theme:</strong> Stability through surgical cuts.
                  <strong style={{ color: '#00a63e' }}> No new classes.</strong> No architectural drift.
                  Each phase fixes a measurable bottleneck with minimal code change.
                </p>
              </div>

              {/* P0 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #1890ff', marginTop: 16 }}>
                <h3 style={{ color: '#1890ff' }}>
                  <i className="fas fa-flag-checkered" style={{ marginRight: 8 }} />
                  P0 — Integration Test Baseline
                </h3>
                <p><strong>Theme:</strong> Measurable stability baseline before any changes.</p>
                <p><strong>What was implemented:</strong> A 12-step centrifuge end-to-end integration test that exercises
                the full pipeline (Intent Parser → Router → Template → MCP → Playwright → Verify).</p>
                <p><strong>Key contribution:</strong> Provides a measurable pass-rate baseline. Every subsequent phase
                must not regress this baseline.</p>
                <p style={{ background: '#f0f8ff', padding: '8px 12px', borderLeft: '3px solid #1890ff', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Establishes baseline pass-rate % — every V6 phase must maintain or improve it.
                </p>
              </div>

              {/* P1 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #722ed1' }}>
                <h3 style={{ color: '#722ed1' }}>
                  <i className="fas fa-shield-alt" style={{ marginRight: 8 }} />
                  P1 — IntentHint Schema Contract
                </h3>
                <p><strong>Theme:</strong> Single source of truth for IntentHint shape, enforced on both sides.</p>
                <p><strong>What was implemented:</strong></p>
                <ul style={{ lineHeight: 2 }}>
                  <li>Pydantic <code>extra='forbid'</code> in <code>intent_hint.py</code> — schema violations raise immediately</li>
                  <li>Mirror <code>IntentHintRecord.Validate()</code> in <code>IntentHintRecord.cs</code> — C# side rejects the same invalid fields</li>
                  <li>Deleted ~20 schema-drift P-Fix patches: <code>NormalizeRoutedToolArgsForSediment</code>, 3-way schema compat code, etc.</li>
                </ul>
                <p><strong>Key contribution:</strong> Schema violations are now caught at the boundary, not deep in the pipeline.
                Makes <strong>V7 shared_actions/ possible</strong> — a stable schema is a prerequisite for shared action abstractions.</p>
                <p style={{ background: '#f9f0ff', padding: '8px 12px', borderLeft: '3px solid #722ed1', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Schema-drift patches: ~20 → 0. Boundary validation: runtime-only → compile-time + runtime.
                </p>
              </div>

              {/* P2 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #13c2c2' }}>
                <h3 style={{ color: '#13c2c2' }}>
                  <i className="fas fa-bolt" style={{ marginRight: 8 }} />
                  P2 — post-step Task.Run Async
                </h3>
                <p><strong>Theme:</strong> Move user-invisible DB writes off the critical path.</p>
                <p><strong>What was implemented:</strong> 11 user-invisible DB writes moved to <code>Task.Run</code>
                in <code>OrchestratorStepExecutor.cs</code>:
                CapabilityLearned upsert, RunHistory update, CapabilityGap report, ExecutionTrace append,
                DebugInfo write, AuditDom record, etc.</p>
                <p><strong>Key contribution:</strong> Critical-path latency dropped significantly. The user only waits
                for the action that affects the next step; everything observability-related happens in the background.</p>
                <div className={styles.insightBox + ' ' + styles.insightBoxWarn} style={{ marginTop: 12 }}>
                  <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#ff9500' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>Rejected: BackgroundTaskQueue</div>
                    We explicitly rejected a new <code>BackgroundTaskQueue</code> class as over-engineering for 11 writes.
                    <code>Task.Run</code> is sufficient — no new abstraction, no new lifecycle to manage.
                  </div>
                </div>
                <p style={{ background: '#e6fffb', padding: '8px 12px', borderLeft: '3px solid #13c2c2', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Per-step latency: baseline → <strong>−3 to −6 seconds</strong>. No new classes added.
                </p>
              </div>

              {/* P3 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #00a63e' }}>
                <h3 style={{ color: '#00a63e' }}>
                  <i className="fas fa-check-double" style={{ marginRight: 8 }} />
                  P3 — Verify Path via Schema
                </h3>
                <p><strong>Theme:</strong> Verify steps shouldn't pay the LLM routing tax.</p>
                <p><strong>What was implemented:</strong> Verify steps now skip <code>RouteViaLlmAsync</code> entirely.
                They consume the <code>VerifyAssertion</code> schema directly via <code>VerifyEngine</code> — no LLM call,
                no function-calling round-trip, no template rendering.</p>
                <p><strong>Key contribution:</strong> Verify steps (which often dominate case duration) now run in
                schema-driven fast-path. The LLM is only consulted for non-verify steps where routing is genuinely ambiguous.</p>
                <p style={{ background: '#f0fff0', padding: '8px 12px', borderLeft: '3px solid #00a63e', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Verify step duration: <strong>19-26s → ≤3s</strong> (per verify step).
                </p>
              </div>

              {/* P4 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #fa8c16' }}>
                <h3 style={{ color: '#fa8c16' }}>
                  <i className="fas fa-trash-alt" style={{ marginRight: 8 }} />
                  P4 — Remove Task.Delay(2000)
                </h3>
                <p><strong>Theme:</strong> Delete speculative sleeps — they mask real bugs.</p>
                <p><strong>What was implemented:</strong> Deleted the 2-second <code>Task.Delay(2000)</code> sleep on
                P1Verify gate retry in <code>OrchestratorStepExecutor</code>. The delay was added defensively but never
                linked to a real condition.</p>
                <p><strong>Key contribution:</strong> Every verify retry now saves 2 seconds. More importantly,
                removing the sleep surfaced the real retry condition (a missing selector wait) that the sleep was hiding.</p>
                <p style={{ background: '#fff7e6', padding: '8px 12px', borderLeft: '3px solid #fa8c16', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Per verify retry: <strong>−2s</strong> (and one hidden bug fixed).
                </p>
              </div>

              {/* P5 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #ff4d4f' }}>
                <h3 style={{ color: '#ff4d4f' }}>
                  <i className="fas fa-fingerprint" style={{ marginRight: 8 }} />
                  P5 — TemplateHash Column (FastPath Safety)
                </h3>
                <p><strong>Theme:</strong> Make FastPath invalidation automatic when templates change.</p>
                <p><strong>What was implemented:</strong></p>
                <ul style={{ lineHeight: 2 }}>
                  <li>EF migration <code>AddTemplateHashToCapabilityLearned</code> (idempotent SQL)</li>
                  <li><code>CapabilityLearnedEntity.TemplateHash</code> property</li>
                  <li>54 existing records backfilled with empty hash (forces re-sediment on next hit)</li>
                  <li><code>template_base.py</code> computes SHA-256 of <code>shared_ui_helpers.py.tpl</code> + project templates</li>
                  <li><code>GetByFourTupleAsync</code> WHERE clause: <code>stored_hash == current_hash OR stored_hash is empty</code></li>
                </ul>
                <p><strong>Key contribution:</strong> FastPath no longer serves stale scripts after a template edit.
                This is the prerequisite that makes FastPath safe to leave enabled in production.</p>
                <p style={{ background: '#fff1f0', padding: '8px 12px', borderLeft: '3px solid #ff4d4f', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Stale FastPath hits after template change: persistent → <strong>0 (auto-invalidated)</strong>.
                </p>
              </div>

              {/* P6 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #722ed1' }}>
                <h3 style={{ color: '#722ed1' }}>
                  <i className="fas fa-broom" style={{ marginRight: 8 }} />
                  P6 — Template Cleanup
                </h3>
                <p><strong>Theme:</strong> Remove dead code and duplicates that obscure real bugs.</p>
                <p><strong>What was implemented:</strong></p>
                <ul style={{ lineHeight: 2 }}>
                  <li>Deleted 39 <code>print()</code> statements across 13 template files</li>
                  <li>Deleted 5 <code>logger.debug()</code> calls (duplicated by ExecutionTrace)</li>
                  <li>Removed 30 duplicate helper definitions (consolidated into <code>shared_ui_helpers.py.tpl</code>)</li>
                  <li><strong>Fixed real BUG:</strong> <code>_modal_is_open</code> defined twice in <code>ups.form_template</code> —
                  the second definition silently shadowed the first, masking modal-detection failures</li>
                </ul>
                <p><strong>Key contribution:</strong> Template files now read like specification, not debug log.
                The shadowed <code>_modal_is_open</code> fix alone resolved several mysterious modal-handling regressions.</p>
                <p style={{ background: '#f9f0ff', padding: '8px 12px', borderLeft: '3px solid #722ed1', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Template lines: ~5200 → ~4100. Real bugs surfaced: 1 (<code>_modal_is_open</code> shadowing).
                </p>
              </div>

              {/* P7 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #13c2c2' }}>
                <h3 style={{ color: '#13c2c2' }}>
                  <i className="fas fa-cogs" style={{ marginRight: 8 }} />
                  P7 — Auto-Generated helper_manifest.json
                </h3>
                <p><strong>Theme:</strong> Make template helper inventory visible at dev time.</p>
                <p><strong>What was implemented:</strong> MCP startup scans all template files, extracts helper signatures
                via AST parsing, and writes to <code>helper_manifest.json</code>.</p>
                <p><strong>Current manifest snapshot:</strong></p>
                <ul style={{ lineHeight: 2 }}>
                  <li><strong>223</strong> helper functions indexed</li>
                  <li><strong>62</strong> duplicates detected (same name, different file)</li>
                  <li><strong>4</strong> dead code helpers (defined but never called)</li>
                </ul>
                <p><strong>Key contribution:</strong> The manifest is dev-time visibility, not runtime — it surfaces
                the duplicate/dead-helper debt that P6 began paying down. Enables future refactors to be evidence-driven.</p>
                <p style={{ background: '#e6fffb', padding: '8px 12px', borderLeft: '3px solid #13c2c2', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Helper visibility: zero → <strong>223 indexed, 62 dupes flagged, 4 dead-code flagged</strong>.
                </p>
              </div>

              {/* P8 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #fa8c16' }}>
                <h3 style={{ color: '#fa8c16' }}>
                  <i className="fas fa-project-diagram" style={{ marginRight: 8 }} />
                  P8 — Test Impact Map
                </h3>
                <p><strong>Theme:</strong> Answer "which cases do I regression-test when helper X changes?"</p>
                <p><strong>What was implemented:</strong> <code>test_impact_map.json</code> maps the full dependency chain:</p>
                <div className={styles.codeBlock} style={{ marginTop: 12 }}>
                  <pre style={{ margin: 0, color: '#95de64', fontSize: 12, lineHeight: 1.8 }}>{`helper function
   ↓ used by
template file (e.g., oneforma/form_template.py.tpl)
   ↓ triggered by
four_tuple (project, context, action, target_type)
   ↓ exercised by
case_ids: [42, 117, 203, ...]`}</pre>
                </div>
                <p><strong>Current map snapshot:</strong> 21 templates × 53 four-tuples indexed.</p>
                <p><strong>Key contribution:</strong> Editing a helper now has a concrete regression-test list,
                not a guess. This is what makes future V7 refactors auditable.</p>
                <p style={{ background: '#fff7e6', padding: '8px 12px', borderLeft: '3px solid #fa8c16', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Regression scope clarity: guesswork → <strong>21 × 53 indexed mapping</strong>.
                </p>
              </div>

              {/* P9 */}
              <div className={styles.card} style={{ borderLeft: '4px solid #00a63e' }}>
                <h3 style={{ color: '#00a63e' }}>
                  <i className="fas fa-tv" style={{ marginRight: 8 }} />
                  P9 — HelperManifest Visualization Page
                </h3>
                <p><strong>Theme:</strong> Make P7+P8 data browsable, not just JSON-on-disk.</p>
                <p><strong>What was implemented:</strong> <code>HelperManifest.tsx</code> at <code>/helper-manifest</code> route
                (Docs dropdown entry). Features:</p>
                <ul style={{ lineHeight: 2 }}>
                  <li><strong>Search</strong> — find helper by name across all templates</li>
                  <li><strong>Filter</strong> — all / shared / overridden / orphan (dead code)</li>
                  <li><strong>Project dropdown</strong> — scope to oneforma / flow / ups / intune</li>
                  <li><strong>Code snippet expand</strong> — click a helper to see its implementation inline</li>
                </ul>
                <p><strong>Key contribution:</strong> The dev-time visibility from P7+P8 is now accessible to anyone
                with a browser. No JSON parsing, no shell scripts.</p>
                <p style={{ background: '#f0fff0', padding: '8px 12px', borderLeft: '3px solid #00a63e', fontSize: 13 }}>
                  <strong>Benchmark:</strong> Helper browse UX: JSON file → <strong>interactive page at /helper-manifest</strong>.
                </p>
              </div>
            </div>

            {/* ─── Section 2: V6→V7 Evolution Path ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-road" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Section 2: V6→V7 Evolution Path</div>
                  <div className={styles.sectionSubtitle}>Why V6 first, why V7 is a separate effort</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Version</th>
                      <th>Goal</th>
                      <th>Approach</th>
                      <th>New Architecture?</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>V6</strong></td>
                      <td>Stability</td>
                      <td>Surgical cuts — fix the worst hotspots without adding abstractions</td>
                      <td style={{ background: '#fff1f0' }}>No (zero new classes)</td>
                    </tr>
                    <tr>
                      <td><strong>V7</strong></td>
                      <td>Architecture</td>
                      <td>New <code>shared_actions/</code> layer — consolidate cross-project helpers into a versioned contract</td>
                      <td style={{ background: '#f0fff0' }}>Yes (new shared_actions/ layer)</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-link" style={{ marginRight: 6, color: '#722ed1' }} /> How V6 Unblocks V7
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>V6 Phase</th><th>What It Fixes</th><th>V7 Prerequisite It Enables</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>P1</strong> Schema Contract</td>
                      <td>IntentHint shape drift</td>
                      <td>Makes shared actions possible — a stable schema is the contract <code>shared_actions/</code> builds on</td>
                    </tr>
                    <tr>
                      <td><strong>P6</strong> Template Cleanup</td>
                      <td>30 duplicate helpers, shadowed functions</td>
                      <td>Consolidates shared helpers — gives V7 a clean starting set to migrate into <code>shared_actions/</code></td>
                    </tr>
                    <tr>
                      <td><strong>P7 + P8</strong> Manifest + Impact Map</td>
                      <td>Invisible helper inventory</td>
                      <td>Provides change-impact analysis — V7 refactors can be audited against <code>test_impact_map.json</code></td>
                    </tr>
                    <tr>
                      <td><strong>P5</strong> TemplateHash</td>
                      <td>Stale FastPath cache after template edit</td>
                      <td>Makes FastPath safe — V7 <code>shared_actions/</code> changes auto-invalidate cached capabilities</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#ff9500' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why V7 is a Separate Effort</div>
                  <ol style={{ margin: '8px 0 0 20px', lineHeight: 2 }}>
                    <li><strong>Scope risk:</strong> Mixing V7 scope (new architecture) with V6 (surgical fixes)
                    risks destabilizing the V6 stability wins mid-stream.</li>
                    <li><strong>Review gating:</strong> V7 needs its own OpenSpec review — the <code>shared_actions/</code>
                    contract affects every project template and must be approved independently.</li>
                    <li><strong>Reversibility:</strong> If V7's <code>shared_actions/</code> layer turns out wrong,
                    V6's surgical fixes still ship. Bundling them couples rollback scope.</li>
                  </ol>
                </div>
              </div>

              <div className={styles.card} style={{ background: '#1a1a2f', color: '#fff' }}>
                <div className={styles.cardTitle} style={{ color: '#00a63e' }}>
                  <i className="fas fa-info-circle" style={{ marginRight: 6 }} /> V7 Current Status
                </div>
                <ul style={{ lineHeight: 2, color: '#ccc' }}>
                  <li>Spec written to <strong style={{ color: '#fff' }}>§10.9</strong> of the architecture doc</li>
                  <li><code style={{ color: '#ff3b30' }}>shared_actions/</code> directory: <strong>NOT created</strong></li>
                  <li><code style={{ color: '#ff3b30' }}>v7-OpenSpec.md</code>: <strong>NOT started</strong></li>
                  <li>V6 P1-P9 must remain stable for at least one release cycle before V7 work begins</li>
                </ul>
              </div>
            </div>

            {/* ─── Section 3: FastPath Closed-Loop Delete ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#ff4d4f' }}>
                  <i className="fas fa-recycle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Section 3: FastPath Closed-Loop Delete</div>
                  <div className={styles.sectionSubtitle}>Why one FastPath failure now removes the bad capability immediately</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333' }}>
                  <strong>FastPath</strong> is the <em>CapabilityLearned fast-path</em> (Phase 2 in the step execution pipeline).
                  On a four-tuple hit with confidence ≥ 0.5, FastPath generates a script directly from the cached
                  IntentHintJson — bypassing the expensive LLM routing call.
                </p>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#333', marginTop: 12 }}>
                  When FastPath fails, the previous behavior was <em>degrade</em> (confidence −0.3). A bad capability
                  could persist for 2+ failures before being auto-disabled. The new behavior is
                  <strong> closed-loop delete</strong>:
                </p>
              </div>

              <div className={styles.card}>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <i className="fas fa-times-circle" />
                      <div>FastPath Step Fails</div>
                      <small>result.Status == 'failed' after retry</small>
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <i className="fas fa-trash-alt" />
                      <div>DeleteAsync</div>
                      <small>soft-delete CapabilityLearned record</small>
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <i className="fas fa-route" />
                      <div>Next Run: Query Misses</div>
                      <small>BaseIsDelete == 0 filter</small>
                    </div>
                  </div>
                  <div className={styles.flowArrow}>↓</div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <i className="fas fa-brain" />
                      <div>LLM Routing Takes Over</div>
                      <small>generates fresh script</small>
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-check-circle" />
                      <div>On Success: UpsertAsync</div>
                      <small>re-sediments fresh capability</small>
                    </div>
                    <div className={styles.flowArrow}>→</div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <i className="fas fa-redo" />
                      <div>FastPath Can Hit Again</div>
                      <small>closed loop complete</small>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code" style={{ marginRight: 6, color: '#ff4d4f' }} /> Two Call Sites
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Location</th><th>Trigger</th><th>Code</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>OrchestratorStepExecutor.cs</code> L1124</td>
                      <td>Retry exhausted, <code>result.Status == 'failed'</code></td>
                      <td><code>await _capabilityLearnedBll.DeleteAsync(_currentStepLearnedId)</code></td>
                    </tr>
                    <tr>
                      <td><code>OrchestratorStepExecutor.cs</code> L3999</td>
                      <td>Unhandled exception during execution</td>
                      <td><code>await _capabilityLearnedBll.DeleteAsync(_currentStepLearnedId)</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>By Design: Retry Success Does NOT Delete</div>
                  Delete fires <strong>only</strong> when <code>result.Status == 'failed'</code> after retry exhaustion.
                  If FastPath fails but the HealRouter retry succeeds (using an LLM-generated script), the capability
                  is <strong>NOT deleted</strong> — the failure was a temporary page-state issue, not a fundamentally
                  broken cached intent. This avoids deleting good capabilities on transient flakes.
                </div>
              </div>
            </div>

            {/* ─── Section 4: AutoJob Slow SQL Root Cause (B9) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#fa8c16' }}>
                  <i className="fas fa-tachometer-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Section 4: AutoJob Slow SQL Root Cause (B9)</div>
                  <div className={styles.sectionSubtitle}>18+ second queries that exhausted the ADO.NET connection pool</div>
                </div>
              </div>

              <div className={styles.card} style={{ borderLeft: '4px solid #ff4d4f' }}>
                <h3 style={{ color: '#ff4d4f' }}>
                  <i className="fas fa-exclamation-triangle" style={{ marginRight: 8 }} /> Symptom
                </h3>
                <p>AutoJob queries took <strong>18+ seconds</strong> on Azure SQL, exhausting the ADO.NET connection pool.
                AutoJob would stall, no new cases would be picked up, and in-flight cases would time out waiting for
                their next step dispatch.</p>
              </div>

              <div className={styles.card} style={{ borderLeft: '4px solid #ff9500' }}>
                <h3 style={{ color: '#ff9500' }}>
                  <i className="fas fa-search" style={{ marginRight: 8 }} /> Root Cause
                </h3>
                <p><code>PostTestCaseToAIAgentJob.cs</code> called <code>GetList(new TestCaseRunHistoryParam())</code> —
                a SELECT * that loaded three large columns per row:</p>
                <ul style={{ lineHeight: 2 }}>
                  <li><code>ActualResult</code> — 1MB+ Base64 (full verify result JSON)</li>
                  <li><code>TestStepComplete</code> — 500KB+ (full step list with intent hints)</li>
                  <li><code>IssueSummary</code> — variable-size LLM diagnostic blob</li>
                </ul>
                <p>The query only needed <code>RunGuid</code>, <code>RunStatus</code>, <code>TestCaseId</code>, and
                <code> ProjectId</code> for concurrency counting — but EF Core loaded everything by default.</p>
              </div>

              <div className={styles.card} style={{ borderLeft: '4px solid #00a63e' }}>
                <h3 style={{ color: '#00a63e' }}>
                  <i className="fas fa-wrench" style={{ marginRight: 8 }} /> Fix
                </h3>
                <p>New method <code>GetRunningLightListByProjectAsync(long? projectId, List&lt;TestCaseRunStatus&gt; runningStatuses)</code>
                with a <code>.Select()</code> projection that excludes the big Base64 fields:</p>
                <div className={styles.codeBlock} style={{ marginTop: 12 }}>
                  <pre style={{ margin: 0, color: '#95de64', fontSize: 12, lineHeight: 1.8 }}>{`// Before (slow): SELECT * including 1MB+ Base64 columns
var runs = await _runHistoryBll.GetList(new TestCaseRunHistoryParam { ... });

// After (fast): project only the columns AutoJob actually needs
var runs = await _runHistoryBll.GetRunningLightListByProjectAsync(
    projectId,
    new List<TestCaseRunStatus> { TestCaseRunStatus.Running, TestCaseRunStatus.Recording }
);`}</pre>
                </div>
                <p style={{ marginTop: 12 }}>Three call sites updated:</p>
                <ul style={{ lineHeight: 2 }}>
                  <li><code>PostTestCaseToAIAgentJob.cs</code> L215 — concurrency check</li>
                  <li><code>PostTestCaseToAIAgentJob.cs</code> L154 — <code>MarkStaleNoStartAsBlockedAsync</code></li>
                  <li><code>StartupConsistencyCheckService.cs</code> L22 — startup consistency check</li>
                </ul>
              </div>

              <div className={styles.card} style={{ background: '#1a1a2f', color: '#fff' }}>
                <p style={{ fontSize: 16, lineHeight: 1.8 }}>
                  <i className="fas fa-chart-line" style={{ color: '#00a63e', marginRight: 12, fontSize: 20 }} />
                  AutoJob query latency: <strong style={{ color: '#ff3b30' }}>18s+</strong> → <strong style={{ color: '#00a63e' }}>&lt;500ms</strong>
                </p>
                <p style={{ fontSize: 14, lineHeight: 1.8, color: '#ccc', marginTop: 8 }}>
                  Connection pool pressure eliminated. AutoJob now picks up new cases within the next polling tick
                  instead of stalling for half a minute.
                </p>
              </div>
            </div>

            {/* ─── Section 5: Real-World Breakpoints (B1-B9) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={styles.sectionIcon} style={{ background: '#722ed1' }}>
                  <i className="fas fa-bug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Section 5: Real-World Breakpoints (B1–B9)</div>
                  <div className={styles.sectionSubtitle}>Production incidents that shaped the V6 effort</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '5%' }}>#</th>
                      <th style={{ width: '30%' }}>Breakpoint</th>
                      <th style={{ width: '12%' }}>Status</th>
                      <th>Fix Summary</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>B1</strong></td>
                      <td>CapabilityGap project field inconsistency (<code>pid_xxx</code> vs <code>oneforma</code>)</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td>BLL layer <code>NormalizeProjectKey</code> — DB stores <code>oneforma</code>; logs may show <code>pid_xxx</code> as input only</td>
                    </tr>
                    <tr>
                      <td><strong>B2</strong></td>
                      <td>Strict mode retry bypasses HealRouter</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td>Retry block entry calls <code>HealRouter.Classify</code> (with <code>caseContext</code>), branches by strategy</td>
                    </tr>
                    <tr>
                      <td><strong>B3</strong></td>
                      <td>Cascaded failure does not trigger early-fail</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td>Added <code>FailFast</code> strategy + <code>IsCascadedFailure</code> check; <code>Classify</code> returns <code>FailFast</code> → <code>goto skipRetry</code></td>
                    </tr>
                    <tr>
                      <td><strong>B4</strong></td>
                      <td><code>AutoLockHealedStepsAsync</code> was dead code (never invoked)</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td><code>ClosedLoopService</code> static <code>RecordHealedStep</code> cache + <code>FinalizeAsync</code> hook; retry-success path calls <code>RecordHealedStep</code></td>
                    </tr>
                    <tr>
                      <td><strong>B5</strong></td>
                      <td><code>ClosedLoopService</code> does not handle <code>Recording</code> status</td>
                      <td style={{ background: '#fff7e6', color: '#fa8c16' }}><strong>PENDING</strong></td>
                      <td>L112 only checks <code>RunStatus == Finished</code>; must skip <code>Recording</code> (= 5) state to avoid marking in-progress recordings as Finished</td>
                    </tr>
                    <tr>
                      <td><strong>B6</strong></td>
                      <td>L1VerdictEngine misclassifies Create button as <code>MODAL_TRIGGER</code></td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td>Added <code>has_modal_open</code> parameter — Create button is only <code>MODAL_TRIGGER</code> if a modal is actually open</td>
                    </tr>
                    <tr>
                      <td><strong>B7</strong></td>
                      <td>radix-ui / shadcn-dialog modal detection failure</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td>Added 4 selectors for radix-ui / shadcn / vaul dialog wrappers to <code>dialog_selectors</code></td>
                    </tr>
                    <tr>
                      <td><strong>B8</strong></td>
                      <td><code>CapabilityLearnedEntity</code> missing <code>TemplateHash</code> column</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED (V6 P5)</strong></td>
                      <td>EF migration <code>AddTemplateHashToCapabilityLearned</code> + 54 records backfilled with empty hash (force re-sediment)</td>
                    </tr>
                    <tr>
                      <td><strong>B9</strong></td>
                      <td>AutoJob slow SQL (SELECT * loading 1MB+ Base64)</td>
                      <td style={{ background: '#f0fff0', color: '#00a63e' }}><strong>FIXED</strong></td>
                      <td>New <code>GetRunningLightListByProjectAsync</code> with <code>.Select()</code> projection — 18s+ → &lt;500ms (see Section 4)</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Pattern: Most Breakpoints Are Diagnosable from Evidence</div>
                  B1-B9 share a common shape: a defensive code path that worked in the happy case but silently
                  misbehaved under specific conditions (modal open, recording state, large payload). The fix is
                  always to make the implicit assumption explicit — pass <code>has_modal_open</code>, project only
                  needed columns, skip <code>Recording</code> status. The Case-Fail Diagnostic SOP codifies this
                  evidence-first approach.
                </div>
              </div>
            </div>
          </div>
        </>
      )}

    </div>
  );
};

export default EvolveGuide;
