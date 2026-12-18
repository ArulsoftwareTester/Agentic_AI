import { useState } from 'react';
import styles from '../McpGuide/index.module.less';

/* ═══════════════════════════════════════════════════════════════════════════
 *  ContextCapture.tsx — Context Capture & Intent Hint Architecture
 *
 *  The "Why": Standardization phase produced step sequences, not state graphs.
 *  Executors and Routers were "divining" context from one line of text.
 *  This page documents the P0-A fix: structured intent_hint + CaseExecutionContext.
 *
 *  Reviewed by: 1 PO · 2 BA · Architecture Team
 *  Language: English (illustrated, diagram-rich)
 * ═══════════════════════════════════════════════════════════════════════════ */

// ─── Collapsible Component (mirrors McpGuide) ───
const Collapsible = ({
  title,
  children,
  defaultOpen = false,
}: {
  title: string;
  children: React.ReactNode;
  defaultOpen?: boolean;
}) => {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={styles.collapsible}>
      <div className={styles.collapsibleHeader} onClick={() => setOpen(!open)}>
        <span>{title}</span>
        <i
          className={`fas fa-chevron-down ${styles.collapsibleArrow} ${
            open ? styles.collapsibleArrowOpen : ''
          }`}
        />
      </div>
      {open && <div className={styles.collapsibleBody}>{children}</div>}
    </div>
  );
};

// ─── Tab Switch ───
type TabKey =
  | 'overview'
  | 'intent-hint'
  | 'context-flow'
  | 'router'
  | 'executor'
  | 'autohealing'
  | 'dom-signature'
  | 'apex-architecture'
  | 'verification'
  | 'self-heal-radar'
  | 'recorder';

const ContextCapture = () => {
  const [activeTab, setActiveTab] = useState<TabKey>('overview');

  return (
    <div className={styles.guidePage}>
      {/* ─── Top Navigation ─── */}
      <div className={styles.topNav}>
        <div className={styles.topNavInner}>
          <div className={styles.topNavBrand}>
            <i className="fas fa-project-diagram" />
            Context Capture Hub
          </div>
          <div className={styles.topNavTabs}>
            <button
              className={`${styles.topNavTab} ${activeTab === 'overview' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('overview')}
            >
              <i className="fas fa-eye" style={{ marginRight: 6 }} />Overview
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'intent-hint' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('intent-hint')}
            >
              <i className="fas fa-tag" style={{ marginRight: 6 }} />Intent Hint
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'context-flow' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('context-flow')}
            >
              <i className="fas fa-stream" style={{ marginRight: 6 }} />Context Flow
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'router' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('router')}
            >
              <i className="fas fa-route" style={{ marginRight: 6 }} />Router Decision
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'executor' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('executor')}
            >
              <i className="fas fa-microchip" style={{ marginRight: 6 }} />Executor
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'autohealing' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('autohealing')}
            >
              <i className="fas fa-wrench" style={{ marginRight: 6 }} />AutoHealing
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'dom-signature' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('dom-signature')}
            >
              <i className="fas fa-fingerprint" style={{ marginRight: 6 }} />DomSignature
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'apex-architecture' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('apex-architecture')}
            >
              <i className="fas fa-sitemap" style={{ marginRight: 6 }} />APEX Architecture
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'verification' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('verification')}
            >
              <i className="fas fa-check-circle" style={{ marginRight: 6 }} />Verification
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'self-heal-radar' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('self-heal-radar')}
            >
              <i className="fas fa-satellite-dish" style={{ marginRight: 6 }} />Self-Heal Radar
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'recorder' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('recorder')}
            >
              <i className="fas fa-video" style={{ marginRight: 6 }} />Recorder V3
            </button>
          </div>
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 1: Overview — The Problem & The Fix
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'overview' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-project-diagram" /> P0-A · Shipped 2026-06-23
              </div>
              <h1>
                Context Capture
                <br />
                Intent Hint &amp; CaseExecutionContext
              </h1>
              <p className={styles.heroDesc}>
                The standardization phase used to emit step sequences with no state graph. Routers and
                executors were <strong>divining</strong> context from a single line of text. P0-A introduces{' '}
                <code>intent_hint</code> (structured intent from the LLM) and{' '}
                <code>CaseExecutionContext</code> (per-run state object) so decisions are based on{' '}
                <strong>evidence</strong>, not guesswork.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}>
                  <i className="fas fa-calendar" /> Updated 2026-06-23
                </span>
                <span className={`${styles.tag} ${styles.tagGreen}`}>
                  <i className="fas fa-users" /> 1 PO · 2 BA · Architecture Team
                </span>
                <span className={`${styles.tag} ${styles.tagPurple}`}>
                  <i className="fas fa-code-branch" /> Replaces "Step N-1: action (passed)" string
                </span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: The Problem ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Problem: Context Was a String</div>
                  <div className={styles.sectionSubtitle}>
                    Before P0-A, the entire case context passed to the router was one line of text
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Legacy context payload (pre-P0-A)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// OrchestratorStepExecutor.cs (legacy)
previousStepsContext: $"Step N-1: {_lastPassedStepAction} (passed)"

// Example payload actually sent to LLM Router:
"Step N-1: Click the 'Status' dropdown (passed)"`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    The LLM had to infer <em>which dropdown was opened</em>, <em>whether it&apos;s still
                    open</em>, <em>what table columns exist</em> — all from one sentence. This is{' '}
                    <strong>divination, not engineering</strong>.
                  </p>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-bug ${styles.insightIcon}`} style={{ color: '#cf1322' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Symptom: Multi-select Dropdown Misroutes</div>
                  Step 2 selects a dropdown. Step 3 clicks an option in the same dropdown. The legacy
                  router saw Step 3 as a fresh <code>click</code> action with no context, routed it to{' '}
                  <code>click_button_or_text</code> instead of <code>structured_intent_executor</code> with{' '}
                  <code>context=form</code>. Result: locator mismatch, timeout, false failure.
                </div>
              </div>
            </div>

            {/* ─── Section 2: The Fix ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-check-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Fix: Two Structured Signals</div>
                  <div className={styles.sectionSubtitle}>
                    intent_hint (per-step intent) + CaseExecutionContext (per-run state)
                  </div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#1890ff' }}>
                    1
                  </div>
                  <div className={styles.principleTitle}>intent_hint</div>
                  <div className={styles.principleDesc}>
                    Emitted by the standardization LLM. A structured JSON object attached to every step,
                    declaring <code>context</code>, <code>action</code>, <code>target_type</code>,{' '}
                    <code>label</code>, <code>value</code>, <code>column</code>, <code>row</code>, and
                    inheritance hints. The router reads it first and skips keyword guessing.
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#52c41a' }}>
                    2
                  </div>
                  <div className={styles.principleTitle}>CaseExecutionContext</div>
                  <div className={styles.principleDesc}>
                    A C# object held by <code>OrchestratorStepExecutor</code> for the entire run. Tracks{' '}
                    <code>LastPassedStepNo</code>, <code>OpenDropdownLabel</code>, and resolves{' '}
                    <code>inherits_label_from</code>. Serialized to JSON and fed to the router alongside{' '}
                    intent_hint.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Before vs After — Router input</div>
                <div className={styles.cardBody}>
                  <div className={styles.comparison}>
                    <div className={styles.comparisonBad}>
                      <div className={styles.comparisonLabelBad}>BEFORE (P0-A)</div>
                      <div className={styles.codeBlock} style={{ margin: 0 }}>
                        <pre style={{ margin: 0 }}>{`previousStepsContext:
  "Step N-1: Click 'Status' dropdown (passed)"

// LLM must guess:
//   - Which dropdown? Still open?
//   - Is this a form or page context?
//   - Should I inherit the label?`}</pre>
                      </div>
                    </div>
                    <div className={styles.comparisonGood}>
                      <div className={styles.comparisonLabelGood}>AFTER (P0-A)</div>
                      <div className={styles.codeBlock} style={{ margin: 0 }}>
                        <pre style={{ margin: 0 }}>{`intentHint:
  {"context":"form","action":"select",
   "label":"Status","value":"Submitted",
   "inherits_label_from":2}

caseContext:
  {"last_passed_step_no":2,
   "open_dropdown_label":"Status"}

// LLM follows intent_hint directly:
//   → route to structured_intent_executor
//   → context=form, label=Status`}</pre>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 3: Expert Consensus ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-users" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Expert Consensus (10-Expert Review)</div>
                  <div className={styles.sectionSubtitle}>
                    Three agreements that shaped P0-A
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Consensus</th>
                      <th>Champions</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>C1</td>
                      <td>
                        <strong>Context loss is more severe than tool count.</strong> Solve context first.
                      </td>
                      <td>Experts 2 / 7 / 9</td>
                    </tr>
                    <tr>
                      <td>C2</td>
                      <td>
                        <strong>Dual-track must converge</strong>, but the path is "add context → then
                        remove old tools", not the reverse.
                      </td>
                      <td>Experts 1 / 10</td>
                    </tr>
                    <tr>
                      <td>C3</td>
                      <td>
                        <strong>4 platforms share one interface contract</strong>, not one executor
                        implementation.
                      </td>
                      <td>Experts 4 / 6</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why context beat tool-count as P0</div>
                  Tool count affects developer velocity. Context loss affects{' '}
                  <strong>pass rate</strong> — the metric users feel. The 10-expert panel unanimously
                  ranked context capture as P0 and deferred dead-code cleanup to P1.
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 2: Intent Hint — Schema & Field Reference
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'intent-hint' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-tag" /> Structured Intent
              </div>
              <h1>
                intent_hint
                <br />
                Schema &amp; Field Reference
              </h1>
              <p className={styles.heroDesc}>
                <code>intent_hint</code> is a JSON object emitted by the standardization LLM and attached
                to every <code>TestStep</code>. It is the <strong>strong signal</strong> the router
                consumes first. When present, the router skips keyword inference entirely.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Schema ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-database" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Field Schema</div>
                  <div className={styles.sectionSubtitle}>
                    10 fields cover table / form / page / menu / modal contexts
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Type</th>
                      <th>Values</th>
                      <th>Purpose</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>
                        <code>context</code>
                      </td>
                      <td>string</td>
                      <td>table | form | page | menu | modal</td>
                      <td>Where the action happens — drives executor dispatch</td>
                    </tr>
                    <tr>
                      <td>
                        <code>action</code>
                      </td>
                      <td>string</td>
                      <td>click | fill | select | verify | navigate | toggle | scroll | upload | wait | keyboard</td>
                      <td>Verb — drives executor method selection</td>
                    </tr>
                    <tr>
                      <td>
                        <code>target_type</code>
                      </td>
                      <td>string</td>
                      <td>input | dropdown | button | menu_item | icon | cell | row | column_header | link | checkbox | tab</td>
                      <td>Element kind — refines locator strategy</td>
                    </tr>
                    <tr>
                      <td>
                        <code>label</code>
                      </td>
                      <td>string</td>
                      <td>e.g. "Status", "Job Name"</td>
                      <td>Semantic locator label — preferred over CSS/XPath</td>
                    </tr>
                    <tr>
                      <td>
                        <code>value</code>
                      </td>
                      <td>string</td>
                      <td>e.g. "Submitted", "admin@test.com"</td>
                      <td>Value to fill or select</td>
                    </tr>
                    <tr>
                      <td>
                        <code>column</code>
                      </td>
                      <td>string</td>
                      <td>e.g. "Name", "Created At"</td>
                      <td>Table column name — for cell/row targeting</td>
                    </tr>
                    <tr>
                      <td>
                        <code>row</code>
                      </td>
                      <td>string</td>
                      <td>e.g. "first", "last", "2"</td>
                      <td>Row identifier within a table</td>
                    </tr>
                    <tr>
                      <td>
                        <code>inherits_label_from</code>
                      </td>
                      <td>int</td>
                      <td>step_no of the source step</td>
                      <td>Multi-select dropdown: inherit label from the step that opened it</td>
                    </tr>
                    <tr>
                      <td>
                        <code>wait_navigation</code>
                      </td>
                      <td>bool</td>
                      <td>true | false</td>
                      <td>Whether to wait for page navigation after the action</td>
                    </tr>
                    <tr>
                      <td>
                        <code>expected</code>
                      </td>
                      <td>bool</td>
                      <td>true | false</td>
                      <td>For verify/toggle actions — expected end state</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 2: Worked Examples ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-lightbulb" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Worked Examples</div>
                  <div className={styles.sectionSubtitle}>
                    Three real step sequences showing intent_hint in action
                  </div>
                </div>
              </div>

              <Collapsible title="Example 1: Multi-select Dropdown (inherits_label_from)" defaultOpen>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0 }}>{`Step 2 — Open the 'Status' dropdown
  action: "Click the 'Status' dropdown"
  intent_hint: {
    "context": "form",
    "action": "select",
    "target_type": "dropdown",
    "label": "Status"
  }

Step 3 — Pick 'Submitted' from the same dropdown
  action: "Click 'Submitted' in the list"
  intent_hint: {
    "context": "form",
    "action": "select",
    "target_type": "menu_item",
    "value": "Submitted",
    "inherits_label_from": 2      // ← inherit "Status" from Step 2
  }

// ResolveStepIntentHint resolves Step 3's label to "Status"
// (inherited from Step 2's intent_hint.label)
// Router routes both steps to structured_intent_executor, context=form`}</pre>
                </div>
              </Collapsible>

              <Collapsible title="Example 2: Table Cell Click">
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0 }}>{`Step 5 — Click the 'Name' cell in the first row
  action: "Click the first row's Name cell"
  intent_hint: {
    "context": "table",
    "action": "click",
    "target_type": "cell",
    "column": "Name",
    "row": "first"
  }

// TableExecutor receives column="Name", row="first"
// → resolves column header, locates first data row, clicks intersection`}</pre>
                </div>
              </Collapsible>

              <Collapsible title="Example 3: Navigation with Wait">
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0 }}>{`Step 7 — Click the 'zh-CN' language link
  action: "Click 'zh-CN' to switch language"
  intent_hint: {
    "context": "page",
    "action": "click",
    "target_type": "link",
    "value": "zh-CN",
    "wait_navigation": true       // ← wait for page reload after click
  }

// PageExecutor clicks the link, then waits for load state
// (post_action.wait_navigation=true)`}</pre>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 3: Recognition Rules ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-clipboard-list" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Recognition Rules (for the Standardization LLM)</div>
                  <div className={styles.sectionSubtitle}>
                    How the LLM decides which fields to populate
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <ul className={styles.checklist}>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>context=table</strong> when the step mentions "row", "column", "cell",
                        "list", "grid", or a known table name.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>context=form</strong> when the step mentions "input", "dropdown",
                        "select", "fill", "checkbox", or a form field label.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>context=menu</strong> when the step mentions "menu", "navigation",
                        "submenu", or a hierarchical path like "A &gt; B &gt; C".
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>inherits_label_from=N</strong> when the current step operates on an
                        element opened by step N (e.g. clicking an option in a dropdown opened by step
                        N).
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>wait_navigation=true</strong> when the action triggers a page change
                        (link click, form submit, language switch).
                      </span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 3: Context Flow — End-to-End Data Pipeline
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'context-flow' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-stream" /> 9-Stage Pipeline
              </div>
              <h1>
                Context Flow
                <br />
                End-to-End Data Pipeline
              </h1>
              <p className={styles.heroDesc}>
                From the standardization LLM to the executor and back. Nine stages form a closed loop —
                every step&apos;s outcome updates the context that the next step consumes.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Pipeline Diagram ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The 9-Stage Closed Loop</div>
                  <div className={styles.sectionSubtitle}>
                    Standardize → Parse → Init → Execute → Cache → Route → Normalize → Run → Update
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div
                  style={{
                    fontFamily: 'monospace',
                    fontSize: 11,
                    lineHeight: 1.55,
                    background: '#0a1a2f',
                    color: '#95de64',
                    padding: 20,
                    borderRadius: 8,
                    overflowX: 'auto',
                  }}
                >
                  <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────────┐
│  ① STANDARDIZE  (01-StandardizeTestSteps LLM)                   │
│     in : user NL step description                                │
│     out: {step_no, action, expectation, intent_hint{...}}        │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ② PARSE  (OrchestratorStepParser.ParseStandardizedSteps)        │
│     JSON → TestStep.IntentHint (string)                          │
│     TestStep.ParsedIntentHint (lazy → IntentHint object)         │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ③ INIT  (ExecuteAllStepsAsync entry)                            │
│     _caseContext = new CaseExecutionContext()                    │
│     _allStepsForContext = steps                                  │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ④ EXECUTE  (ExecuteSingleStepAsync for step N)                  │
│     GetIntentHintJson(step) → resolve inherits_label_from       │
│     RouteViaLlmAsync(                                            │
│       stepDescription,                                           │
│       previousStepsContext: _caseContext.ToRouterContextJson(),  │
│       intentHint: GetIntentHintJson(step))                       │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ⑤ CACHE  (OrchestratorToolRouter)                               │
│     cacheKey = stepDescription + "|" + contextHash              │
│     contextHash = MD5(caseContextJson + "|" + intentHintJson)   │
│     hit  → return cached route (saves 3-5s LLM call)            │
│     miss → call LLM                                             │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ⑥ ROUTE  (03-McpToolRouter-Agent-System.txt)                    │
│     userPrompt = BuildUserPrompt(step, caseContext, intentHint) │
│     prompt rule: "intent_hint present → follow it, skip guess"  │
│     LLM out: {tool:"structured_intent_executor",                │
│               arguments:{intent:{...mapped fields}}}            │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ⑦ NORMALIZE  (Python structured_intent_executor)                │
│     target_type → target.type                                    │
│     wait_navigation → post_action.wait_navigation               │
│     expected (string) → bool                                     │
│     dispatch by intent.context:                                  │
│       table → TableExecutor                                       │
│       form  → FormExecutor                                        │
│       page  → PageExecutor                                        │
│       menu  → navigate_hierarchical_menu                          │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ⑧ RUN  (FormExecutor / TableExecutor / PageExecutor)           │
│     use intent.label/value/column/row to locate & act            │
│     return {status, context_update?}                             │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│  ⑨ UPDATE  (after step N passed)                                 │
│     resolvedHint = ResolveStepIntentHint(step)                  │
│     _caseContext.UpdateOnStepPassed(step, resolvedHint)         │
│       → LastPassedStepNo = N                                     │
│       → action=select  → OpenDropdownLabel = hint.label         │
│       → action=click option → OpenDropdownLabel = null          │
│     next step N+1 routes with fresh _caseContext                 │
└─────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>
            </div>

            {/* ─── Section 2: CaseExecutionContext ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-database" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>CaseExecutionContext (C#)</div>
                  <div className={styles.sectionSubtitle}>
                    Per-runGuid state object held by OrchestratorStepExecutor
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Key members</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`internal class CaseExecutionContext
{
    int LastPassedStepNo;            // last successful step number
    string OpenDropdownLabel;        // label of currently-open dropdown

    // Serialized JSON fed to the LLM Router
    string ToRouterContextJson();

    // Called after each step passes — mutates state
    void UpdateOnStepPassed(TestStep step, IntentHint resolvedHint);

    // Resolves inherits_label_from by looking up step N's intent_hint.label
    string ResolveInheritedLabel(IntentHint hint, List<TestStep> allSteps);
}`}</pre>
                  </div>

                  <table className={styles.guideTable} style={{ marginTop: 16 }}>
                    <thead>
                      <tr>
                        <th>State Transition</th>
                        <th>Trigger</th>
                        <th>Effect</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>OpenDropdownLabel = hint.label</td>
                        <td>step.action == "select" &amp;&amp; target_type == "dropdown"</td>
                        <td>Next step can inherit the label</td>
                      </tr>
                      <tr>
                        <td>OpenDropdownLabel = null</td>
                        <td>step.action == "click" &amp;&amp; target_type == "menu_item"</td>
                        <td>Dropdown closed — stop inheriting</td>
                      </tr>
                      <tr>
                        <td>LastPassedStepNo = N</td>
                        <td>step N returns passed</td>
                        <td>Enables inherits_label_from=N lookups</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* ─── Section 3: Cache Isolation ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Cache Isolation via contextHash</div>
                  <div className={styles.sectionSubtitle}>
                    Same step description, different context → different route
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p>
                    The legacy cache key was <code>stepDescription.ToLower()</code>. If Step 3 ran in
                    context A and later the same description appeared in context B, the cache returned
                    context A&apos;s route — a silent misroute.
                  </p>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// P0-A cache key
cacheKey = stepDescription.Trim().ToLower() + "|" + contextHash
contextHash = MD5(caseContextJson + "|" + intentHintJson).Substring(0, 8)

// Same step "Click 'Submitted' in the list":
//   context A (dropdown closed) → hash "a1b2c3d4" → route to click_button
//   context B (dropdown open)   → hash "e5f6g7h8" → route to structured_intent_executor
// Cache no longer cross-contaminates contexts.`}</pre>
                  </div>
                  <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                    <i
                      className={`fas fa-bolt ${styles.insightIcon}`}
                      style={{ color: '#00a63e' }}
                    />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>Performance note</div>
                      MD5 of a short JSON string is &lt; 1ms. The hash cost is negligible compared to the
                      3-5s LLM call it protects against misrouting.
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 4: Router Decision — How the LLM Consumes intent_hint
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'router' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-route" /> LLM Router
              </div>
              <h1>
                Router Decision Logic
                <br />
                How intent_hint Drives Routing
              </h1>
              <p className={styles.heroDesc}>
                The router prompt now opens with an <strong>intent_hint priority block</strong>. When
                intent_hint is present, the LLM follows it directly and skips keyword inference. This
                turns routing from guessing into following instructions.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Prompt Anatomy ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-file-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Prompt Anatomy (03-McpToolRouter-Agent-System.txt)</div>
                  <div className={styles.sectionSubtitle}>
                    The intent_hint priority block sits at the very top
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div
                  style={{
                    fontFamily: 'monospace',
                    fontSize: 11,
                    lineHeight: 1.55,
                    background: '#0a1a2f',
                    color: '#95de64',
                    padding: 20,
                    borderRadius: 8,
                    overflowX: 'auto',
                  }}
                >
                  <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────────┐
│  SYSTEM PROMPT (top of file)                                     │
├─────────────────────────────────────────────────────────────────┤
│  ╔═══════════════════════════════════════════════════════════╗  │
│  ║  intent_hint PRIORITY BLOCK (P0-A addition)                ║  │
│  ║  "If user prompt contains intent_hint JSON, follow it      ║  │
│  ║   directly. Skip keyword inference."                       ║  │
│  ║                                                            ║  │
│  ║  context=table → structured_intent_executor, context=table ║  │
│  ║  context=form  → structured_intent_executor, context=form  ║  │
│  ║  context=page  → structured_intent_executor, context=page  ║  │
│  ║  context=menu  → navigate_hierarchical_menu                ║  │
│  ║  context=modal → structured_intent_executor, context=modal ║  │
│  ║                                                            ║  │
│  ║  Field mapping:                                            ║  │
│  ║    intent_hint.action       → intent.action                ║  │
│  ║    intent_hint.target_type  → intent.target.type           ║  │
│  ║    intent_hint.label        → intent.target.semantic_locator.label ║
│  ║    intent_hint.value        → intent.value                 ║  │
│  ║    intent_hint.column       → intent.target.semantic_locator.column ║
│  ║    intent_hint.row          → intent.target.semantic_locator.row ║
│  ║    intent_hint.wait_navigation → intent.post_action.wait_navigation ║
│  ║    intent_hint.expected     → intent.expected              ║  │
│  ╚═══════════════════════════════════════════════════════════╝  │
│                                                                 │
│  Legacy keyword→tool mapping rules (fallback only)              │
│  ...                                                             │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│  USER PROMPT (built by BuildUserPrompt)                          │
├─────────────────────────────────────────────────────────────────┤
│  Current step structured intent (intent_hint, prioritize):      │
│  {"context":"form","action":"select","label":"Status",          │
│   "value":"Submitted","inherits_label_from":2}                  │
│                                                                 │
│  Previous step context (structured case context):               │
│  {"last_passed_step_no":2,"open_dropdown_label":"Status"}       │
│                                                                 │
│  Current operation: Click 'Submitted' in the list               │
│                                                                 │
│  Select the appropriate MCP tool and extract parameters.        │
│  Prioritize intent_hint's context/action/target_type to route   │
│  to structured_intent_executor, mapping label/value/column/row  │
│  to intent parameters. If intent_hint lacks label, inherit      │
│  from case context's open_dropdown_label.                       │
└─────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Decision Tree ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-code-branch" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Router Decision Tree</div>
                  <div className={styles.sectionSubtitle}>
                    intent_hint present → follow; absent → keyword fallback
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div
                  style={{
                    fontFamily: 'monospace',
                    fontSize: 11,
                    lineHeight: 1.55,
                    background: '#0a1a2f',
                    color: '#95de64',
                    padding: 20,
                    borderRadius: 8,
                    overflowX: 'auto',
                  }}
                >
                  <pre style={{ margin: 0 }}>{`                  ┌─────────────────────┐
                  │  Receive step +    │
                  │  intentHint +      │
                  │  caseContext        │
                  └──────────┬──────────┘
                             │
                  ┌──────────▼──────────┐
                  │  intent_hint null?  │
                  └──────────┬──────────┘
                   YES ┌─────┴─────┐ NO
                       │           │
          ┌────────────▼──┐  ┌─────▼────────────────────┐
          │ Keyword       │  │ Read intent_hint.context │
          │ fallback      │  └─────┬────────────────────┘
          │ (legacy path) │        │
          └───────────────┘  ┌─────▼─────┐
                             │  table?   │──YES──▶ structured_intent_executor
                             └─────┬─────┘         (context=table)
                          NO ┌─────┴─────┐
                             │  form?    │──YES──▶ structured_intent_executor
                             └─────┬─────┘         (context=form)
                          NO ┌─────┴─────┐
                             │  page?    │──YES──▶ structured_intent_executor
                             └─────┬─────┘         (context=page)
                          NO ┌─────┴─────┐
                             │  menu?    │──YES──▶ navigate_hierarchical_menu
                             └─────┬─────┘
                          NO ┌─────┴─────┐
                             │  modal?   │──YES──▶ structured_intent_executor
                             └─────┬─────┘         (context=modal)
                                   │ NO
                                   ▼
                          Keyword fallback`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i
                  className={`fas fa-exclamation-circle ${styles.insightIcon}`}
                  style={{ color: '#faad14' }}
                />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>When intent_hint is absent</div>
                  If the standardization LLM failed to emit intent_hint (e.g. ambiguous step), the router
                  falls back to the legacy keyword→tool mapping. This preserves backward compatibility —
                  P0-A is additive, not breaking.
                </div>
              </div>
            </div>

            {/* ─── Section 3: BuildUserPrompt ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-code" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>BuildUserPrompt (C# helper)</div>
                  <div className={styles.sectionSubtitle}>
                    Assembles the user prompt with intent_hint first, context second
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.codeBlock}>
                  <pre style={{ margin: 0 }}>{`private static string BuildUserPrompt(
    string stepDescription,
    string caseContextJson,
    string intentHintJson)
{
    var sb = new StringBuilder();
    bool hasHint = !string.IsNullOrWhiteSpace(intentHintJson);
    bool hasCtx  = !string.IsNullOrWhiteSpace(caseContextJson);

    if (hasHint)
    {
        sb.Append("Current step structured intent (intent_hint, prioritize):\\n");
        sb.Append(intentHintJson).Append("\\n\\n");
    }
    if (hasCtx)
    {
        sb.Append("Previous step context (structured case context):\\n");
        sb.Append(caseContextJson).Append("\\n\\n");
    }
    sb.Append("Current operation: ").Append(stepDescription).Append("\\n\\n");
    sb.Append("Select the appropriate MCP tool and extract parameters.");
    if (hasHint)
    {
        sb.Append(" Prioritize intent_hint's context/action/target_type to route");
        sb.Append(" to structured_intent_executor, mapping label/value/column/row");
        sb.Append(" to intent parameters.");
    }
    if (hasCtx)
    {
        sb.Append(" If intent_hint lacks label, inherit from case context's");
        sb.Append(" open_dropdown_label.");
    }
    return sb.ToString();
}`}</pre>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 5: Executor — Python-side Normalization & Dispatch
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'executor' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-microchip" /> Python Executor
              </div>
              <h1>
                Executor Normalization
                <br />
                &amp; Context Dispatch
              </h1>
              <p className={styles.heroDesc}>
                The Python <code>structured_intent_executor</code> receives the routed intent and
                normalizes field names (LLM may use varying keys) before dispatching to the correct
                executor by <code>intent.context</code>.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Normalization ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-wrench" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Intent Normalization (P0-A additions)</div>
                  <div className={styles.sectionSubtitle}>
                    Three new compatibility shims for intent_hint direct-pass fields
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Direct-pass field (intent_hint)</th>
                      <th>Normalized to (executor expects)</th>
                      <th>Why</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>
                        <code>target_type</code> (top-level)
                      </td>
                      <td>
                        <code>target.type</code>
                      </td>
                      <td>LLM may place target_type at root instead of nested</td>
                    </tr>
                    <tr>
                      <td>
                        <code>wait_navigation</code> (top-level)
                      </td>
                      <td>
                        <code>post_action.wait_navigation</code>
                      </td>
                      <td>LLM may place wait_navigation at root instead of post_action</td>
                    </tr>
                    <tr>
                      <td>
                        <code>expected</code> (string "true"/"false")
                      </td>
                      <td>
                        <code>expected</code> (bool)
                      </td>
                      <td>intent_hint may serialize bool as string; executor needs native bool</td>
                    </tr>
                  </tbody>
                </table>

                <div className={styles.codeBlock} style={{ marginTop: 16 }}>
                  <pre style={{ margin: 0 }}>{`# nl_tools_registry.py — structured_intent_executor
# P0-A: compatibility shims for intent_hint direct-pass fields

# target_type at root → target.type
_target = parsed.get("target", {})
if not _target.get("type") and parsed.get("target_type"):
    _target["type"] = parsed.pop("target_type")
    parsed["target"] = _target

# wait_navigation at root → post_action.wait_navigation
_post = parsed.get("post_action", {})
if "wait_navigation" in parsed and "wait_navigation" not in _post:
    _post["wait_navigation"] = parsed.pop("wait_navigation")
    parsed["post_action"] = _post

# expected string → bool
if "expected" in parsed and isinstance(parsed["expected"], str):
    _exp = parsed["expected"].lower().strip()
    if _exp in ("true", "false"):
        parsed["expected"] = _exp == "true"`}</pre>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Context Dispatch ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-share-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Context-Based Dispatch</div>
                  <div className={styles.sectionSubtitle}>
                    One entry, four executors — chosen by intent.context
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div
                  style={{
                    fontFamily: 'monospace',
                    fontSize: 11,
                    lineHeight: 1.55,
                    background: '#0a1a2f',
                    color: '#95de64',
                    padding: 20,
                    borderRadius: 8,
                    overflowX: 'auto',
                  }}
                >
                  <pre style={{ margin: 0 }}>{`structured_intent_executor(intent)
        │
        │  read intent.target.semantic_locator.context
        │
        ├── context="table" ──▶ TableExecutor
        │                          ├─ click    (cell, row, column_header)
        │                          ├─ verify   (cell text)
        │                          ├─ input    (editable cell)
        │                          └─ ellipsis (row action menu)
        │
        ├── context="form"  ──▶ FormExecutor
        │                          ├─ fill     (input, textarea)
        │                          ├─ select   (dropdown, menu_item)
        │                          ├─ toggle   (checkbox, switch)
        │                          ├─ submit   (button)
        │                          ├─ verify   (field value)
        │                          └─ clear    (input)
        │
        ├── context="page"  ──▶ PageExecutor
        │                          ├─ click    (button, icon, link, tab)
        │                          ├─ navigate (menu path)
        │                          ├─ verify   (text, element visible)
        │                          ├─ fill     (page-level input)
        │                          └─ hover-trigger (icon menu)
        │
        ├── context="menu"  ──▶ navigate_hierarchical_menu
        │                          └─ navigate (menu_path "A > B > C")
        │
        └── context="modal" ──▶ FormExecutor (modal treated as form)
                                   ├─ fill
                                   ├─ select
                                   └─ submit / cancel`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i
                  className={`fas fa-info-circle ${styles.insightIcon}`}
                  style={{ color: '#1890ff' }}
                />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why modal reuses FormExecutor</div>
                  A modal dialog is structurally a form (inputs, dropdowns, submit/cancel buttons). Routing
                  modal to FormExecutor avoids a fifth executor and keeps the verb set unified. The{' '}
                  <code>context=modal</code> flag only affects popup-dismissal logic, not the action verbs.
                </div>
              </div>
            </div>

            {/* ─── Section 3: Platform Specialization ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-layer-group" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Platform Specialization</div>
                  <div className={styles.sectionSubtitle}>
                    Same interface contract, different executor implementations per UI framework
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Platform</th>
                      <th>UI Framework</th>
                      <th>Executor Implementation</th>
                      <th>Locator Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Flow</td>
                      <td>Ant Design</td>
                      <td>Shared FormExecutor / TableExecutor / PageExecutor</td>
                      <td>flow.yaml</td>
                    </tr>
                    <tr>
                      <td>OneForma</td>
                      <td>Element Plus</td>
                      <td>Shared FormExecutor / TableExecutor / PageExecutor</td>
                      <td>oneforma.yaml</td>
                    </tr>
                    <tr>
                      <td>Intune</td>
                      <td>Fluent UI + FxDashboard</td>
                      <td>intune_formexecutor / intune_pageexecutor / intune_tableexecutor</td>
                      <td>intune.yaml (P0-B pending)</td>
                    </tr>
                    <tr>
                      <td>UPS</td>
                      <td>TBD (audit-dom)</td>
                      <td>TBD (shared or specialized)</td>
                      <td>ups.yaml (P2)</td>
                    </tr>
                  </tbody>
                </table>

                <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                  <i
                    className={`fas fa-handshake ${styles.insightIcon}`}
                    style={{ color: '#00a63e' }}
                  />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>Contract unification (Expert Consensus C3)</div>
                    All four platforms accept the same <code>intent_hint</code> schema and dispatch through
                    the same <code>structured_intent_executor</code> entry. The difference is only which
                    executor implementation handles the context — invisible to the router and the
                    standardization LLM.
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 6: AutoHealing — Failure Scene Capture & Clue Injection
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'autohealing' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-wrench" /> AutoHealing 2.0 · P0-D + P0-Trail + P2 + P3 · Shipped 2026-06-23
              </div>
              <h1>
                AutoHealing
                <br />
                Failure Scene Capture &amp; Clue Injection
              </h1>
              <p className={styles.heroDesc}>
                The legacy AutoHealing retried with only the error string and a fresh HTML snapshot. The
                LLM was <strong>blind to why it failed</strong>. Three coordinated changes (P0-D scene
                capture, P2 audit_clue injection, P3 prompt guidance) now give the retry LLM the same
                evidence a human engineer would demand: <strong>screenshot, DOM diagnostics, structured
                intent, and page state</strong>.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}>
                  <i className="fas fa-camera" /> P0-D: Failure-scene screenshot + HTML
                </span>
                <span className={`${styles.tag} ${styles.tagGreen}`}>
                  <i className="fas fa-stethoscope" /> P0-D: Structured DiagnosticClueJson
                </span>
                <span className={`${styles.tag} ${styles.tagPurple}`}>
                  <i className="fas fa-syringe" /> P2: audit_clue injection into retry LLM
                </span>
                <span className={`${styles.tag} ${styles.tagOrange}`}>
                  <i className="fas fa-comment-dots" /> P3: System prompt context rules
                </span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: The Problem ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Problem: Blind Retry</div>
                  <div className={styles.sectionSubtitle}>
                    Legacy AutoHealing fed the LLM an error string + fresh HTML — no DOM diagnostics, no
                    intent, no page state
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Legacy retry payload (pre-P0-D)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// OrchestratorStepExecutor.cs (legacy retry)
retryScript = await GeneratePlaywrightScript(
    step, retryHtml, cancellationToken,
    previousFailureSummary: "Timeout 30000ms - element not visible",
    previousFailedSteps: base64Script);
// ❌ No screenshot of the failure moment
// ❌ No DOM diagnostics (which framework? dropdown closed? skeleton?)
// ❌ No intent_hint (what was the step trying to do semantically?)
// ❌ No caseContext (which dropdown is open? table columns?)`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    The LLM saw <code>"Timeout 30000ms"</code> and a fresh HTML snapshot taken{' '}
                    <strong>after</strong> the failure. It had no way to know the dropdown was closed, the
                    skeleton was still spinning, or a modal was blocking. Retries often repeated the same
                    mistake — <strong>blind retry, same failure</strong>.
                  </p>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-bug ${styles.insightIcon}`} style={{ color: '#cf1322' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Symptom: FluentUI Dropdown Retry Loop</div>
                  Step fails with "element not visible" because the ms-Dropdown was never clicked to
                  expand. Retry LLM generates the same locator (targeting the option inside the closed
                  dropdown) → same timeout → case fails permanently. The LLM never knew{' '}
                  <em>the dropdown was closed</em>.
                </div>
              </div>
            </div>

            {/* ─── Section 2: P0-D Failure Scene Capture ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-camera" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>P0-D: Failure Scene Capture</div>
                  <div className={styles.sectionSubtitle}>
                    Screenshot + HTML at the failure moment, plus structured DiagnosticClueJson
                  </div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#cf1322' }}>
                    1
                  </div>
                  <div className={styles.principleTitle}>Failure-moment screenshot</div>
                  <div className={styles.principleDesc}>
                    <code>playwright_manager.py</code> now captures a screenshot in the{' '}
                    <code>_execute_script_on_page</code> failure branch (previously only success branch
                    had screenshots). The <code>img</code> field is preserved in the error result so
                    DebugInfo can store it.
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#fa8c16' }}>
                    2
                  </div>
                  <div className={styles.principleTitle}>HTML preserved on failure</div>
                  <div className={styles.principleDesc}>
                    The <code>html</code> field is no longer <code>null</code> on failure. The exact DOM
                    at the moment of failure is returned, enabling post-mortem analysis without needing to
                    reproduce.
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#1890ff' }}>
                    3
                  </div>
                  <div className={styles.principleTitle}>Structured DiagnosticClueJson</div>
                  <div className={styles.principleDesc}>
                    <code>CaseExecutionOrchestrator.BuildDomDiagnosticClueJson</code> emits a JSON object
                    with <code>page</code>, <code>framework</code>, <code>warnings</code>,{' '}
                    <code>dropdowns</code>, <code>tables</code> — machine-parseable, not free text.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  DiagnosticClueJson schema (stored in DebugInfo.Detail, budget ≤ 2000 chars)
                </div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`{
  "page": {
    "url": "https://intune.microsoft.com/...",
    "title": "Devices - Microsoft Intune admin center"
  },
  "framework": {
    "detected": "FluentUI",
    "evidence": ["fxs-blade=3", "ms-Dropdown=2", "ms-DetailsList=1"]
  },
  "warnings": [
    "FluentUI dropdown closed (2 ms-Dropdown, 0 items open)",
    "No table found on page"
  ],
  "dropdowns": [
    {"label": "Templates", "current_value": ""},
    {"label": "Platform", "current_value": "Windows"}
  ],
  "tables": {
    "headers": ["Name", "Status", "Last sync"],
    "row_count": 0
  }
}`}</pre>
                  </div>
                  <div className={styles.insightBox + ' ' + styles.insightBoxInfo} style={{ marginTop: 12 }}>
                    <i
                      className={`fas fa-info-circle ${styles.insightIcon}`}
                      style={{ color: '#1890ff' }}
                    />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>Why structured JSON, not free text</div>
                      Free-text audit summaries are hard for downstream tools to parse. The JSON schema
                      lets AutoHealing extract specific fields (e.g.{' '}
                      <code>warnings[0]</code>) and feed them to the retry LLM as targeted clues. It also
                      enables future analytics (e.g. "what % of failures involve a closed dropdown?").
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Detail field budget allocation (MaxLength = 2000)</div>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Segment</th>
                        <th>Budget</th>
                        <th>Purpose</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>Header</td>
                        <td>~40</td>
                        <td>"DOM snapshot captured before browser close:"</td>
                      </tr>
                      <tr>
                        <td>auditSummary</td>
                        <td>~800</td>
                        <td>Human-readable audit text (truncated if longer)</td>
                      </tr>
                      <tr>
                        <td>DiagnosticClueJson</td>
                        <td>~1100</td>
                        <td>Structured JSON clue (priority — preserved first)</td>
                      </tr>
                      <tr>
                        <td>Separators</td>
                        <td>~60</td>
                        <td>Newlines + section headers</td>
                      </tr>
                      <tr>
                        <td>
                          <strong>Total</strong>
                        </td>
                        <td>
                          <strong>≤ 2000</strong>
                        </td>
                        <td>Final safety truncate ensures no DB save failure</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* ─── Section 3: P2 audit_clue Injection ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-syringe" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>P2: audit_clue Injection into Retry LLM</div>
                  <div className={styles.sectionSubtitle}>
                    Call audit_dom during retry, extract targeted clues, pass to GeneratePlaywrightScript
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Retry data flow (P2)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`Step fails
  │
  ▼
[OrchestratorStepExecutor] AutoHealing retry path
  │
  ├─ 1. Call McpAuditDom(runGuid, "summary")   ← ~3-5s latency
  │     └─ MCP returns {status, summary:{selectors, dropdown_labels, ...}}
  │
  ├─ 2. ExtractAuditClueForRetry(summary)
  │     └─ Produces human-readable clue string:
  │        "Framework=FluentUI | WARNING: FluentUI dropdown closed (2 ms-Dropdown, 0 items open) |
  │         Dropdowns on page: Templates(), Platform=Windows"
  │
  ├─ 3. Gather retryIntentHint + retryCaseContext (from P1)
  │
  └─ 4. GeneratePlaywrightScript(
         step, retryHtml,
         previousFailureSummary, previousFailureDetails, previousFailedSteps,
         intentHintJson: retryIntentHint,      ← P1
         caseContextJson: retryCaseContext,     ← P1
         auditClue: retryAuditClue)             ← P2 (NEW)
         │
         ▼
       LLM generates corrected script
         (e.g. clicks ms-Dropdown first, waits for items, then selects)`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>ExtractAuditClueForRetry — what clues are extracted</div>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Clue Type</th>
                        <th>Trigger Condition</th>
                        <th>Example Output</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>Framework detection</td>
                        <td>fxs-blade / fui-Button / ms-* selectors &gt; 0</td>
                        <td>
                          <code>Framework=FluentUI (fxs-blade=3, ms-Dropdown=2)</code>
                        </td>
                      </tr>
                      <tr>
                        <td>Dropdown closed</td>
                        <td>el-select &gt; 0 but el-select-dropdown = 0</td>
                        <td>
                          <code>
                            WARNING: ElementPlus dropdown closed — needs click to expand
                          </code>
                        </td>
                      </tr>
                      <tr>
                        <td>FluentUI dropdown closed</td>
                        <td>ms-Dropdown &gt; 0 but ms-Dropdown-items = 0</td>
                        <td>
                          <code>WARNING: FluentUI dropdown closed — needs click to expand</code>
                        </td>
                      </tr>
                      <tr>
                        <td>No table</td>
                        <td>All table selectors = 0</td>
                        <td>
                          <code>WARNING: No table found on page</code>
                        </td>
                      </tr>
                      <tr>
                        <td>Skeleton visible</td>
                        <td>skeleton-box &gt; 0</td>
                        <td>
                          <code>WARNING: Skeleton still visible — page not fully loaded, add wait</code>
                        </td>
                      </tr>
                      <tr>
                        <td>Spinner visible</td>
                        <td>ms-Spinner &gt; 0</td>
                        <td>
                          <code>WARNING: FluentUI Spinner visible — page still loading</code>
                        </td>
                      </tr>
                      <tr>
                        <td>Modal blocking</td>
                        <td>ant-modal / ms-Dialog &gt; 0</td>
                        <td>
                          <code>WARNING: modal open — may block interaction, dismiss first</code>
                        </td>
                      </tr>
                      <tr>
                        <td>Dropdown labels</td>
                        <td>dropdown_labels array non-empty</td>
                        <td>
                          <code>Dropdowns on page: Templates(), Platform=Windows</code>
                        </td>
                      </tr>
                      <tr>
                        <td>Table headers</td>
                        <td>table_headers array non-empty</td>
                        <td>
                          <code>Table headers: Name, Status, Last sync</code>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i
                  className={`fas fa-lightbulb ${styles.insightIcon}`}
                  style={{ color: '#00a63e' }}
                />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why audit_clue beats raw HTML for diagnosis</div>
                  HTML snapshots are huge and noisy. The LLM has to infer "is the dropdown closed?" by
                  inspecting class names. <code>audit_clue</code> pre-computes the answer:{' '}
                  <code>"WARNING: FluentUI dropdown closed"</code>. The LLM spends its token budget on{' '}
                  <strong>fixing</strong> the script, not <strong>diagnosing</strong> the DOM.
                </div>
              </div>
            </div>

            {/* ─── Section 4: P3 System Prompt ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-comment-dots" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>P3: System Prompt Context Rules</div>
                  <div className={styles.sectionSubtitle}>
                    Teach the LLM how to consume intent_hint, caseContext, and audit_clue
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  New section appended to 02-GeneratePlaywrightScript-System.txt
                </div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`【上下文信息利用规则（AutoHealing 增强）】
1. [Intent Hint] — structured intent
   - context=table → locate within table container, use table_headers
   - context=form  → use get_by_label(label)
   - action=select + target_type=dropdown → click to expand FIRST

2. [Case Context] — current page state
   - open_dropdown_label matches step label → dropdown already open, skip expand
   - table_columns → use for precise column targeting

3. [DOM Diagnostic Clue] — failure diagnosis (retry only)
   - Framework=FluentUI → use ms-Dropdown/fui-Button, NOT el-select
   - WARNING: dropdown closed → MUST click to expand before selecting
   - WARNING: skeleton/spinner → add wait_for_selector(hidden)
   - WARNING: modal open → dismiss modal first

4. Priority: DOM Diagnostic Clue > Intent Hint > Case Context > HTML`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Priority rationale</div>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Priority</th>
                        <th>Signal</th>
                        <th>Why this rank</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>1 (highest)</td>
                        <td>DOM Diagnostic Clue</td>
                        <td>Explains <em>why</em> the last attempt failed — must be fixed first</td>
                      </tr>
                      <tr>
                        <td>2</td>
                        <td>Intent Hint</td>
                        <td>Declares <em>what</em> the step is trying to do — drives locator strategy</td>
                      </tr>
                      <tr>
                        <td>3</td>
                        <td>Case Context</td>
                        <td>Shows <em>current state</em> — avoids redundant actions (e.g. re-expanding)</td>
                      </tr>
                      <tr>
                        <td>4 (lowest)</td>
                        <td>HTML snapshot</td>
                        <td>Fallback for writing the actual CSS/XPath selector</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* ─── Section 5: Before vs After ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-balance-scale" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Before vs After — Retry Payload</div>
                  <div className={styles.sectionSubtitle}>
                    What the retry LLM receives
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <div className={styles.comparison}>
                    <div className={styles.comparisonBad}>
                      <div className={styles.comparisonLabelBad}>BEFORE (legacy AutoHealing)</div>
                      <div className={styles.codeBlock} style={{ margin: 0 }}>
                        <pre style={{ margin: 0 }}>{`GeneratePlaywrightScript(
  step,
  retryHtml,                    // fresh HTML, not failure HTML
  previousFailureSummary:
    "Timeout 30000ms - not visible",
  previousFailedSteps: base64
)
// ❌ No screenshot
// ❌ No DOM diagnostics
// ❌ No intent_hint
// ❌ No caseContext
// ❌ No audit_clue`}</pre>
                      </div>
                    </div>
                    <div className={styles.comparisonGood}>
                      <div className={styles.comparisonLabelGood}>AFTER (P0-D + P1 + P2 + P3)</div>
                      <div className={styles.codeBlock} style={{ margin: 0 }}>
                        <pre style={{ margin: 0 }}>{`GeneratePlaywrightScript(
  step,
  retryHtml,                    // failure-moment HTML (P0-D)
  previousFailureSummary,
  previousFailureDetails,
  previousFailedSteps: base64,
  intentHintJson: {             // P1
    "context":"form",
    "action":"select",
    "label":"Templates",
    "value":"VPN"},
  caseContextJson: {            // P1
    "open_dropdown_label":null,
    "table_columns":["Name"]},
  auditClue:                    // P2 (NEW)
    "Framework=FluentUI |
     WARNING: FluentUI dropdown closed |
     Dropdowns: Templates(), Platform=Windows"
)
// ✅ Failure screenshot stored in DebugInfo
// ✅ Structured DiagnosticClueJson
// ✅ Intent + context + audit clue
// ✅ Prompt knows how to use them (P3)`}</pre>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 6: Verification ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-check-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Verification — How to Confirm AutoHealing 2.0</div>
                  <div className={styles.sectionSubtitle}>
                    Grep these log markers after a retry run
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <ul className={styles.checklist}>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>P0-D screenshot:</strong> Backend log shows{' '}
                        <code>[P0-D] 失败时刻截图异常</code> absent (no screenshot error) and DebugInfo
                        has a non-empty <code>img</code> on failed steps.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>P0-D clue JSON:</strong> DebugInfo.Detail contains{' '}
                        <code>DiagnosticClueJson:</code> section with <code>framework</code> and{' '}
                        <code>warnings</code> fields.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>P2 audit_clue:</strong> Backend log shows{' '}
                        <code>[StepExecutor-AutoHeal] ... auditClue=PRESENT</code> (not ABSENT).
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>P2 non-fatal:</strong> If audit_dom fails, log shows{' '}
                        <code>audit_dom failed (non-fatal)</code> and retry still proceeds without clue
                        (graceful degradation).
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>P3 behavior:</strong> Retry script uses FluentUI selectors (ms-Dropdown)
                        when audit_clue says <code>Framework=FluentUI</code>, and includes a click-to-expand
                        step when clue says <code>WARNING: dropdown closed</code>.
                      </span>
                    </li>
                  </ul>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Grep commands</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`# Backend log — AutoHealing audit_clue injection
grep "StepExecutor-AutoHeal" 2026-06-23.log
grep "auditClue=PRESENT" 2026-06-23.log
grep "audit_dom failed (non-fatal)" 2026-06-23.log

# MCP log — audit_dom called during retry
grep "audit_dom" mcp-2026-06-23.log

# DebugInfo — structured clue present
grep "DiagnosticClueJson" 2026-06-23.log`}</pre>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 5: ExplorationTrail (P0 New) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-map-marked-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>
                    P0-ExplorationTrail: The Fog-of-War Map
                  </div>
                  <div className={styles.sectionSubtitle}>
                    When a locator fails, the executor returns the <strong>full probe history</strong> —
                    like a StarCraft scout that dies in the fog but leaves behind the terrain it explored.
                    The LLM retry no longer repeats dead-end strategies.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Why ExplorationTrail?</div>
                <div className={styles.cardBody}>
                  <p style={{ marginTop: 0 }}>
                    Before P0, <code>_intune_locate_dropdown</code> had <strong>10 probe blocks</strong>{' '}
                    (azc-label, form-label-all, fxc-dropdown-placeholder, combobox-by-label,
                    data-automation-id, ms-Label-ancestor, ms-Dropdown-aria, data-auto-ms-Dropdown,
                    generic-label-for, ms-Dropdown-placeholder, single-ms-Dropdown). Each block tried a
                    different selector strategy. On failure, <strong>all 10 attempts were discarded</strong>{' '}
                    — the function returned <code>None</code> and the caller logged only{' '}
                    <code>"Dropdown not found"</code>.
                  </p>
                  <p>
                    The LLM retry then regenerated a script <strong>without knowing which selectors had
                    already been tried</strong>. It would often repeat the same dead-end strategy, wasting
                    the retry budget. This is the <strong>"fog-of-war" problem</strong>: the scout died,
                    but you never got the map.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>The 8+1 Probe Blocks (StarCraft Analogy)</div>
                <div className={styles.cardBody}>
                  <p style={{ marginTop: 0 }}>
                    Each probe block now records a trail entry:{' '}
                    <code>{'{strategy, selector, found, visible, sample_text}'}</code>. The table below
                    maps each block to its "scout region":
                  </p>
                  <div style={{ overflowX: 'auto' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                      <thead>
                        <tr style={{ background: '#f5f7fa' }}>
                          <th style={{ padding: '8px 10px', textAlign: 'left', borderBottom: '2px solid #e4e7ed' }}>#</th>
                          <th style={{ padding: '8px 10px', textAlign: 'left', borderBottom: '2px solid #e4e7ed' }}>Strategy</th>
                          <th style={{ padding: '8px 10px', textAlign: 'left', borderBottom: '2px solid #e4e7ed' }}>Selector (region scouted)</th>
                          <th style={{ padding: '8px 10px', textAlign: 'left', borderBottom: '2px solid #e4e7ed' }}>StarCraft Analogy</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>1</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>azc-label</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>label[id*='form-label'][class*='azc']:has-text(label)</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Azure portal label → combobox bridge</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>2</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>form-label-all</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>label[id*='form-label']</code> (iterate all)</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Scan all form labels, match by text</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>3</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>fxc-dropdown-placeholder</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>div.fxc-dropdown-placeholder[role='combobox']</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>FX portal dropdown placeholder</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>4</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>combobox-by-label</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>div[role='combobox'][aria-labelledby*='form-label']</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Reverse-lookup label via aria-labelledby</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>5</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>data-automation-id</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>[data-automation-id='label'][role='combobox']</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Microsoft test-automation attribute</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>6</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>ms-Label-ancestor</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>.ms-Label:has-text(label)</code> → ancestor ms-Dropdown</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Fluent UI label → walk up to Dropdown container</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>7</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>ms-Dropdown-aria</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>.ms-Dropdown[aria-label*='label']</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Dropdown with aria-label containing target text</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>8</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>data-auto-ms-Dropdown</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>[data-automation-id='label'].ms-Dropdown</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Combine automation-id + ms-Dropdown class</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>9</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>generic-label-for</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>label:has-text(label)</code> → for attr → ancestor</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Generic HTML label → for attribute → Dropdown</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>10</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>ms-Dropdown-placeholder</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>.ms-Dropdown-titleIsPlaceHolder:has-text(label)</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Placeholder text match (unselected dropdown)</td>
                        </tr>
                        <tr>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>+1</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>single-ms-Dropdown</code></td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}><code>.ms-Dropdown</code> (count==1 fallback)</td>
                          <td style={{ padding: '8px 10px', borderBottom: '1px solid #ebeef5' }}>Last resort: if only 1 dropdown on page, use it</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Trail Entry Schema</div>
                <div className={styles.cardBody}>
                  <p style={{ marginTop: 0 }}>Each probe block appends one entry to <code>_trail</code>:</p>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`{
  "strategy": "azc-label",           // which probe strategy was used
  "selector": "label[id*='form-label'][class*='azc']:has-text('OS')",
  "found": 1,                         // how many elements matched the selector
  "visible": 0,                       // how many of those were visible
  "sample_text": ""                   // first 30 chars of matched element's text (for debugging)
}`}</pre>
                  </div>
                  <p>
                    On <strong>failure</strong>, the executor returns the full trail in the result JSON:
                  </p>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`{
  "status": "failed",
  "error": "Dropdown not found (label='OS Version')",
  "exploration_trail": [
    {"strategy": "azc-label", "selector": "...", "found": 0, "visible": 0, "sample_text": ""},
    {"strategy": "form-label-all", "selector": "label[id*='form-label']", "found": 3, "visible": 3, "sample_text": ""},
    {"strategy": "fxc-dropdown-placeholder", "selector": "...", "found": 0, "visible": 0, "sample_text": ""},
    // ... 8 more entries
  ]
}`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Data Flow: Probe → Trail → DebugInfo → LLM Retry</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────┐
│  intune_formexecutor.py                                     │
│  _intune_locate_dropdown()                                  │
│    ├── probe 1: azc-label          → _trail.append({...})   │
│    ├── probe 2: form-label-all     → _trail.append({...})   │
│    ├── probe 3: fxc-dropdown       → _trail.append({...})   │
│    ├── ... (8 more probes)                                   │
│    └── return None  ← all probes failed                     │
│                                                             │
│  return json.dumps({                                        │
│    "status": "failed",                                      │
│    "error": "Dropdown not found",                           │
│    "exploration_trail": _trail   ← ★ NEW: trail attached    │
│  })                                                         │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  playwright_manager.py: execute_script()                    │
│    parse result JSON                                        │
│    return {                                                 │
│      "status": "error",                                     │
│      "error": result,                                       │
│      "exploration_trail": [...]  ← ★ NEW: preserved on fail │
│    }                                                        │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  OrchestratorStepExecutor.cs                                │
│    execResult.GetValue("exploration_trail")                 │
│    → serialize to JSON string                               │
│    → WriteStepDebugInfoAsync(explorationTrailJson: ...)     │
│    → DebugInfo.Detail now shows:                            │
│      "Exploration Trail: [{strategy: azc-label, ...}, ...]" │
│                                                             │
│    ★ P1 (next phase): pass trail to LLM retry prompt        │
│      "LLM, here are the 10 dead-end strategies.             │
│       Don't repeat them. Try something new."                │
└─────────────────────────────────────────────────────────────┘`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Before vs After: What the LLM Sees on Retry</div>
                <div className={styles.cardBody}>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                    <div style={{ background: '#fef0f0', padding: 12, borderRadius: 6, border: '1px solid #fde2e2' }}>
                      <div style={{ fontWeight: 600, color: '#f56c6c', marginBottom: 8 }}>
                        <i className="fas fa-times-circle" /> Before (Blind)
                      </div>
                      <pre style={{ margin: 0, fontSize: 12 }}>{`Error: "Dropdown not found
(label='OS Version')"

LLM thinks:
  "Maybe I should try
   .ms-Dropdown selector?"

  → repeats probe #7
  → fails again
  → retry budget wasted`}</pre>
                    </div>
                    <div style={{ background: '#f0f9eb', padding: 12, borderRadius: 6, border: '1px solid #e1f3d8' }}>
                      <div style={{ fontWeight: 600, color: '#67c23a', marginBottom: 8 }}>
                        <i className="fas fa-check-circle" /> After (With Trail)
                      </div>
                      <pre style={{ margin: 0, fontSize: 12 }}>{`Error: "Dropdown not found"
Trail: [
  {azc-label, found:0},
  {form-label-all, found:3, visible:3},
  {ms-Dropdown-aria, found:0},
  ...
]

LLM thinks:
  "10 strategies tried,
   3 labels found but no
   dropdown. Maybe I need
   to navigate to a different
   blade first?"

  → generates navigation step
  → actually solves the problem`}</pre>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Verification</div>
                <div className={styles.cardBody}>
                  <ul style={{ margin: 0, paddingLeft: 20 }}>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>MCP log:</strong>{' '}
                        <code>audit_dom using scan_engine (project=intune)</code> appears (not "falling
                        back to inline JS") — confirms SCAN_ENGINE _get_page bug is fixed.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>Backend log:</strong>{' '}
                        <code>[StepExecutor] Exploration trail captured: ... trail_entries=10</code>{' '}
                        appears when a dropdown locate fails.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>DebugInfo.Detail:</strong> Contains{' '}
                        <code>Exploration Trail: [{"{strategy:azc-label,...}"}]</code> section.
                      </span>
                    </li>
                  </ul>
                  <div className={styles.codeBlock} style={{ marginTop: 12 }}>
                    <pre style={{ margin: 0 }}>{`# Confirm SCAN_ENGINE is active (not falling back)
grep "audit_dom using scan_engine" mcp-2026-06-23.log
grep "scan_engine failed, falling back" mcp-2026-06-23.log  # should be empty

# Confirm trail is captured on failure
grep "Exploration trail captured" 2026-06-23.log

# Confirm trail is in DebugInfo
grep "Exploration Trail:" 2026-06-23.log`}</pre>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 6.5: DomSignature — Element DNA Fingerprint
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'dom-signature' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-fingerprint" /> DomSignature · P4.7 + P5.4 · Shipped 2026-06-28
              </div>
              <h1>
                DomSignature
                <br />
                Element DNA Fingerprint
              </h1>
              <p className={styles.heroDesc}>
                <strong>DomSignature is the element&apos;s &quot;DNA fingerprint&quot;.</strong> Instead of
                looking at the element&apos;s name (which the LLM may guess wrong), it looks at what the
                element <em>looks like</em> — tag, CSS classes, ARIA attributes, input type. When the LLM
                says &quot;Username&quot; but the page says &quot;User Name&quot;, DomSignature still
                matches because the structure is identical.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}>
                  <i className="fas fa-dna" /> Structure-based matching
                </span>
                <span className={`${styles.tag} ${styles.tagGreen}`}>
                  <i className="fas fa-language" /> Survives label drift
                </span>
                <span className={`${styles.tag} ${styles.tagPurple}`}>
                  <i className="fas fa-bolt" /> Reduces LLM token cost
                </span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: The Analogy ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-users" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Analogy: Finding a Person in a Crowd</div>
                  <div className={styles.sectionSubtitle}>
                    Two ways to find someone — by name, or by DNA
                  </div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#cf1322' }}>
                    <i className="fas fa-tag" />
                  </div>
                  <div className={styles.principleTitle}>By Name (Label Matching)</div>
                  <div className={styles.principleDesc}>
                    Shout &quot;Zhang San&quot; in a crowd. Works if there&apos;s no duplicate name and the
                    person actually goes by &quot;Zhang San&quot;. But if the LLM says &quot;Username&quot;
                    and the page says &quot;User Name&quot;, you miss. <strong>Brittle to label drift.</strong>
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#52c41a' }}>
                    <i className="fas fa-fingerprint" />
                  </div>
                  <div className={styles.principleTitle}>By DNA (DomSignature)</div>
                  <div className={styles.principleDesc}>
                    Match fingerprints, height, face. Regardless of what name they go by, you find them.
                    DomSignature records tag/classes/aria/type — <strong>not the text</strong>. If the
                    structure matches, it&apos;s the same element.
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>One-line Summary</div>
                  <strong>DomSignature = match by appearance, not by name.</strong> If the LLM guesses the
                  wrong label, no problem — as long as the element looks the same, the system recognizes it.
                </div>
              </div>
            </div>

            {/* ─── Section 2: The Structure ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-code" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>What&apos;s Inside a DomSignature</div>
                  <div className={styles.sectionSubtitle}>
                    5 fields capture the element&apos;s structural identity
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>DomSignature JSON Structure</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`{
  "_v": 1,                          // schema version
  "tag": "button",                  // HTML tag: button? input? a?
  "role": "",                       // ARIA role (if any)
  "classes": "ant-btn ant-btn-primary",  // CSS classes
  "aria_pattern": "aria-label=save", // ARIA attribute pattern
  "data_pattern": ""                // data-* attribute pattern
}`}</pre>
                  </div>
                  <table className={styles.guideTable} style={{ marginTop: 16 }}>
                    <thead>
                      <tr>
                        <th>Field</th>
                        <th>What It Records</th>
                        <th>Why It Matters</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>tag</code></td>
                        <td>HTML tag name</td>
                        <td>Is it a button? input? link? Different tags need different locators</td>
                      </tr>
                      <tr>
                        <td><code>classes</code></td>
                        <td>CSS class names</td>
                        <td><code>ant-btn-primary</code> vs <code>ant-btn-danger</code> — same tag, different intent</td>
                      </tr>
                      <tr>
                        <td><code>aria_pattern</code></td>
                        <td>ARIA attributes</td>
                        <td><code>aria-label=&quot;save&quot;</code> — identifies icon-only buttons</td>
                      </tr>
                      <tr>
                        <td><code>data_pattern</code></td>
                        <td>data-* attributes</td>
                        <td>Framework-specific markers (e.g. <code>data-testid</code>)</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* ─── Section 3: Why It&apos;s Needed ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-bug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why DomSignature Matters</div>
                  <div className={styles.sectionSubtitle}>Two real scenarios where label matching fails</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Scenario 1: LLM Guesses the Wrong Label</div>
                <div className={styles.cardBody}>
                  <div className={styles.comparison}>
                    <div className={styles.comparisonBad}>
                      <div className={styles.comparisonLabelBad}>WITHOUT DomSignature</div>
                      <pre style={{ margin: 0, fontSize: 12, padding: 12, background: '#fff1f0' }}>{`LLM says: "Username"
Page shows: "User Name"

EAD table stores "Username"
→ No text match found
→ LLM must re-guess every time
→ Wastes tokens, slow, flaky`}</pre>
                    </div>
                    <div className={styles.comparisonGood}>
                      <div className={styles.comparisonLabelGood}>WITH DomSignature</div>
                      <pre style={{ margin: 0, fontSize: 12, padding: 12, background: '#f6ffed' }}>{`LLM says: "Username"
Page shows: "User Name"

1st success: records DomSignature
  (tag=input, class=ant-input)

Next time LLM says "Username":
→ No text match in EAD
→ BUT DomSignature matches!
→ System swaps in "User Name"
→ Found on first try`}</pre>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card} style={{ marginTop: 16 }}>
                <div className={styles.cardTitle}>Scenario 2: Icon-Only Button (No Text at All)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`<button aria-label="save"><i class="anticon-save"></i></button>

LLM says: "click the Save button"
Page has: NO "Save" text anywhere`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    Without DomSignature, the LLM can never find this button — there&apos;s no text to match.
                    With DomSignature, the first successful click records{' '}
                    <code>{`{tag:button, aria_pattern:"aria-label=save", class:anticon-save}`}</code>.
                    Next time, even if the LLM says &quot;保存按钮&quot; (Chinese), the structure matches
                    and the button is found instantly.
                  </p>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key Takeaway</div>
                  <strong>Label matching fails when text drifts or is absent.</strong> DomSignature falls
                  back to structure, which is stable across label changes, localization, and LLM
                  hallucinations. This is why EAD (Element Alias Dictionary) uses DomSignature as a
                  secondary match key alongside the label.
                </div>
              </div>
            </div>

            {/* ─── Section 4: How It Flows ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-project-diagram" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>How DomSignature Flows Through the System</div>
                  <div className={styles.sectionSubtitle}>
                    Success path writes it, failure path reads it
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>DomSignature Data Flow</div>
                <div className={styles.cardBody}>
                  <div style={{ background: '#0a1a2f', padding: 20, borderRadius: 12, color: 'white' }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                      <div style={{ background: 'rgba(82,196,26,0.15)', border: '1px solid #52c41a', borderRadius: 8, padding: '12px 16px' }}>
                        <div style={{ fontSize: 12, fontWeight: 600, color: '#52c41a', marginBottom: 6 }}>
                          <i className="fas fa-check-circle" /> SUCCESS PATH (writes DomSignature)
                        </div>
                        <div style={{ fontSize: 13, fontFamily: 'monospace', opacity: 0.9 }}>
                          form_executor → click/fill/submit succeeds → extract_dom_signature(element) →
                          attach to execResult → backend writes to EAD table
                        </div>
                      </div>
                      <div style={{ textAlign: 'center', color: '#8c8c8c', fontSize: 20 }}>↓</div>
                      <div style={{ background: 'rgba(255,77,79,0.15)', border: '1px solid #ff4d4f', borderRadius: 8, padding: '12px 16px' }}>
                        <div style={{ fontSize: 12, fontWeight: 600, color: '#ff4d4f', marginBottom: 6 }}>
                          <i className="fas fa-times-circle" /> FAILURE PATH (reads DomSignature)
                        </div>
                        <div style={{ fontSize: 13, fontFamily: 'monospace', opacity: 0.9 }}>
                          form_executor → locate fails → query EAD by label → no match → query by
                          DomSignature similarity → match found → swap in actual_label → success
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 6.6: APEX Architecture — Adaptive Playwright Execution
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'apex-architecture' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-sitemap" /> APEX · Adaptive Playwright Execution Architecture
              </div>
              <h1>
                APEX Architecture
                <br />
                9-Step Execution Loop
              </h1>
              <p className={styles.heroDesc}>
                <strong>APEX (Adaptive Playwright Execution Architecture)</strong> unifies four platforms
                (OneForma / Flow / Intune / UPS) under one execution pipeline. The 9-step closed loop
                covers: pre-condition → LLM intent → cache-first locate → scan+locate+probe+autoheal →
                action codegen → execute → verdict + EAD learn → retry → fallback. Every step is
                independently deployable and rollback-safe.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}>
                  <i className="fas fa-cogs" /> Unified pipeline
                </span>
                <span className={`${styles.tag} ${styles.tagGreen}`}>
                  <i className="fas fa-shield-halved" /> Self-healing
                </span>
                <span className={`${styles.tag} ${styles.tagPurple}`}>
                  <i className="fas fa-graduation-cap" /> EAD learning
                </span>
                <span className={`${styles.tag} ${styles.tagOrange}`}>
                  <i className="fas fa-rotate" /> 9-step loop
                </span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: The 9-Step Loop ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-stream" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The 9-Step Execution Loop</div>
                  <div className={styles.sectionSubtitle}>
                    Step 0 precondition → Step 8 fallback — a complete closed loop
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>APEX 9-Step Flow</div>
                <div className={styles.cardBody}>
                  <div style={{ background: '#0a1a2f', padding: 20, borderRadius: 12, color: 'white' }}>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {[
                        { step: 0, name: 'Pre-condition', desc: 'Login + page load + popup dismiss', color: '#8c8c8c' },
                        { step: 1, name: 'LLM Intent', desc: 'Standardization LLM emits intent_hint JSON', color: '#1890ff' },
                        { step: 2, name: 'Cache-First Locate', desc: 'Query EAD by label → hit? skip scan', color: '#52c41a' },
                        { step: 3, name: 'Scan + Locate + Probe + AutoHeal', desc: 'Full LocatorEngine pipeline (P5.2 probe inside)', color: '#722ed1' },
                        { step: 4, name: 'ActionCodegen', desc: 'Trim sample_code by action (P3 — slims script)', color: '#fa8c16' },
                        { step: 5, name: 'Execute', desc: 'Playwright runs the generated script', color: '#13c2c2' },
                        { step: 6, name: 'Verdict + EAD Learn', desc: 'Passed → write DomSignature to EAD (P5.4)', color: '#52c41a' },
                        { step: 7, name: 'Adapt & Retry', desc: 'Failed → override label with actual_label, retry once', color: '#faad14' },
                        { step: 8, name: 'Fallback', desc: 'Retry failed → mark step failed (no legacy tool downgrade)', color: '#ff4d4f' },
                      ].map((s) => (
                        <div
                          key={s.step}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 12,
                            padding: '10px 14px',
                            background: 'rgba(255,255,255,0.04)',
                            borderRadius: 8,
                            borderLeft: `4px solid ${s.color}`,
                          }}
                        >
                          <div
                            style={{
                              width: 32,
                              height: 32,
                              borderRadius: '50%',
                              background: s.color,
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              fontWeight: 700,
                              fontSize: 14,
                              flexShrink: 0,
                            }}
                          >
                            {s.step}
                          </div>
                          <div style={{ flex: 1 }}>
                            <div style={{ fontSize: 14, fontWeight: 600, color: 'white' }}>{s.name}</div>
                            <div style={{ fontSize: 12, color: '#8c8c8c', marginTop: 2 }}>{s.desc}</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Two Execution Paths ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-code-branch" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Two Execution Paths (Current Reality)</div>
                  <div className={styles.sectionSubtitle}>
                    form_executor path vs LocatorEngine path — P5.2 bridges the probe gap
                  </div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#1890ff' }}>A</div>
                  <div className={styles.principleTitle}>form_executor Path (Main)</div>
                  <div className={styles.principleDesc}>
                    LLM generates sample_code string → embedded in try template → executed as Python.
                    Probe is called inside <code>_locate_input/_locate_button</code> on failure.
                    <strong> Probe works (P3 integrated).</strong>
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#722ed1' }}>B</div>
                  <div className={styles.principleTitle}>LocatorEngine Path (Fallback)</div>
                  <div className={styles.principleDesc}>
                    playwright_manager calls LocatorEngine directly (e.g. Intune API page.click fallback).
                    Originally no probe. <strong>P5.2 added probe inside locate_icon/button/link</strong> —
                    now both paths have probe support.
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why Two Paths Coexist</div>
                  form_executor handles LLM-generated scripts (most test cases). LocatorEngine handles
                  direct Python calls (Intune API tests, page.click fallbacks). They&apos;re independent —
                  P5.2 added probe to the LocatorEngine path without touching form_executor. Future goal:
                  unify into one pipeline.
                </div>
              </div>
            </div>

            {/* ─── Section 3: P5 Phase Status ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-tasks" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>P5 Phase Status (v2.2 Final)</div>
                  <div className={styles.sectionSubtitle}>
                    After 3 rounds of DeepSeek review — what&apos;s done, what&apos;s deferred
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Phase</th>
                      <th>Description</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>P5.1</strong></td>
                      <td>Cache-first locate (scan_engine → locator_engine)</td>
                      <td><span style={{ color: '#52c41a' }}>✅ Done (backend EAD hard override)</span></td>
                    </tr>
                    <tr>
                      <td><strong>P5.2</strong></td>
                      <td>Probe moved into LocatorEngine (locate_icon/button/link)</td>
                      <td><span style={{ color: '#52c41a' }}>✅ Done (3 entries + 3s timeout)</span></td>
                    </tr>
                    <tr>
                      <td><strong>P5.3</strong></td>
                      <td>Retry entry — actual_label override in retryIntentHint</td>
                      <td><span style={{ color: '#faad14' }}>🟡 Planning (still via LLM, P4.3 covers)</span></td>
                    </tr>
                    <tr>
                      <td><strong>P5.4</strong></td>
                      <td>Success path writes DomSignature to EAD</td>
                      <td><span style={{ color: '#52c41a' }}>✅ Done (clear_input/submit/click_button)</span></td>
                    </tr>
                    <tr>
                      <td><strong>P5.5</strong></td>
                      <td>AutoHeal trigger inside locate_*</td>
                      <td><span style={{ color: '#52c41a' }}>✅ Done (P4.6)</span></td>
                    </tr>
                    <tr>
                      <td><strong>P5.6</strong></td>
                      <td>Scan cache (30s TTL, same page)</td>
                      <td><span style={{ color: '#8c8c8c' }}>⚪ Deferred (not a bottleneck)</span></td>
                    </tr>
                    <tr>
                      <td><strong>Step 8</strong></td>
                      <td>Fallback to legacy tool</td>
                      <td><span style={{ color: '#cf1322' }}>❌ Rejected (failure → mark failed)</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>DeepSeek Round 3 Verdict</div>
                  P5.2 is correct (not over-engineering) — LocatorEngine path genuinely lacked probe. P5.4
                  is the real gap (now closed). Cache (P5.1/P5.6) deferred — not a bottleneck. Step 8
                  rejected — failure → mark failed is simpler and more reliable.
                </div>
              </div>
            </div>

            {/* ─── Section 4: File Map ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-folder-tree" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>APEX Component File Map</div>
                  <div className={styles.sectionSubtitle}>Where each piece lives in the codebase</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Component</th>
                      <th>File</th>
                      <th>Role</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>ScanEngine</code></td>
                      <td>scan_engine.py</td>
                      <td>Scans DOM → snapshot (no locating)</td>
                    </tr>
                    <tr>
                      <td><code>LocatorEngine</code></td>
                      <td>locator_engine.py</td>
                      <td>Locates elements + probe (P5.2) + autoheal (P4.6)</td>
                    </tr>
                    <tr>
                      <td><code>form_executor</code></td>
                      <td>form_executor.py</td>
                      <td>Executes form actions + DomSignature extraction (P5.4)</td>
                    </tr>
                    <tr>
                      <td><code>probes</code></td>
                      <td>probes.py</td>
                      <td>_probe_actual_label + _extract_dom_signature</td>
                    </tr>
                    <tr>
                      <td><code>AutoHealer</code></td>
                      <td>auto_healer.py</td>
                      <td>Learns new locator strategies from failures</td>
                    </tr>
                    <tr>
                      <td><code>ActionCodegen</code></td>
                      <td>action_codegen.py</td>
                      <td>Trims sample_code by action (P3 — slims script)</td>
                    </tr>
                    <tr>
                      <td><code>OrchestratorStepExecutor</code></td>
                      <td>OrchestratorStepExecutor.cs</td>
                      <td>Backend: LLM routing → MCP call → verdict → EAD write</td>
                    </tr>
                    <tr>
                      <td><code>EAD Service</code></td>
                      <td>ElementAliasDictionaryService.cs</td>
                      <td>Stores label + DomSignature, serves hard override</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 7: Verification — How to Confirm P0-A Works
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'verification' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-check-circle" /> Verification
              </div>
              <h1>
                Verification
                <br />
                How to Confirm P0-A Works
              </h1>
              <p className={styles.heroDesc}>
                Three deterministic checks prove P0-A is functioning. Run them after any change to the
                standardization prompt, router, or executor.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Checklist ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-tasks" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Verification Checklist</div>
                  <div className={styles.sectionSubtitle}>
                    From the Four-Platform Spec §4 Phase P0-A
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <ul className={styles.checklist}>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>Determinism:</strong> Run the same case 3 times — the{' '}
                        <code>intent_hint</code> fields must be identical across runs (no LLM drift on
                        context/action).
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>Context inheritance:</strong> "Click &apos;Submitted&apos; in the list"
                        after a dropdown-select step routes to <code>context=form</code> (not{' '}
                        <code>context=page</code>), proving <code>inherits_label_from</code> works.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>Cache isolation:</strong> Same step description in two different contexts
                        produces two different routes (verify via router logs — different contextHash).
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>Backward compatibility:</strong> A step with no intent_hint still routes
                        via the legacy keyword path (no regression).
                      </span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Log Inspection ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-search" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Log Inspection Guide</div>
                  <div className={styles.sectionSubtitle}>
                    What to grep for in MCP and backend logs
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Backend log (YiSha.Admin.WebApi/logs/)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`# Find intent_hint in router logs
grep "intent_hint" 2026-06-23.log

# Find contextHash in cache logs
grep "contextHash" 2026-06-23.log

# Find CaseExecutionContext updates
grep "UpdateOnStepPassed" 2026-06-23.log`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>MCP log (CN_Digital_AITesting_MCPPlaywrightCMP/logs/)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`# Find structured_intent_executor dispatch
grep "structured_intent_executor" mcp-2026-06-23.log

# Find intent normalization
grep "Intent Normalization" mcp-2026-06-23.log

# Find executor dispatch by context
grep "context=" mcp-2026-06-23.log`}</pre>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 3: Rollback ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-undo" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Rollback Plan</div>
                  <div className={styles.sectionSubtitle}>
                    P0-A is additive — rollback is safe and non-breaking
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Component</th>
                        <th>Rollback Action</th>
                        <th>Impact</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>Standardization prompt</td>
                        <td>Remove intent_hint field from output schema</td>
                        <td>Router falls back to keyword path</td>
                      </tr>
                      <tr>
                        <td>Router prompt</td>
                        <td>Remove intent_hint priority block</td>
                        <td>LLM ignores intent_hint even if present</td>
                      </tr>
                      <tr>
                        <td>OrchestratorToolRouter.cs</td>
                        <td>Revert BuildUserPrompt to legacy string context</td>
                        <td>Cache key reverts to stepDescription only</td>
                      </tr>
                      <tr>
                        <td>Python executor</td>
                        <td>Revert normalization shims</td>
                        <td>Direct-pass fields ignored (no error)</td>
                      </tr>
                    </tbody>
                  </table>

                  <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                    <i
                      className={`fas fa-shield-alt ${styles.insightIcon}`}
                      style={{ color: '#00a63e' }}
                    />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>Why rollback is safe</div>
                      Every P0-A change is additive: new fields, new prompt blocks, new normalization
                      shims. Removing them does not break existing fields or paths. The legacy keyword
                      routing remains intact as a fallback.
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 4: Roadmap ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-road" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>What&apos;s Next (P0-B → P3)</div>
                  <div className={styles.sectionSubtitle}>
                    P0-A, P0-D, AutoHealing P2/P3 are done; remaining phases from the Four-Platform Spec
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Phase</th>
                      <th>Task</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>
                        <strong>P0-A</strong>
                      </td>
                      <td>Context Capture (intent_hint + CaseExecutionContext)</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagGreen}`}>Shipped 2026-06-23</span>
                      </td>
                    </tr>
                    <tr>
                      <td>
                        <strong>P0-D</strong>
                      </td>
                      <td>Failure scene capture (screenshot + HTML + DiagnosticClueJson)</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagGreen}`}>Shipped 2026-06-23</span>
                      </td>
                    </tr>
                    <tr>
                      <td>
                        <strong>AutoHealing P2</strong>
                      </td>
                      <td>audit_clue injection into retry LLM (ExtractAuditClueForRetry)</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagGreen}`}>Shipped 2026-06-23</span>
                      </td>
                    </tr>
                    <tr>
                      <td>
                        <strong>AutoHealing P3</strong>
                      </td>
                      <td>System prompt context rules (intent + context + clue priority)</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagGreen}`}>Shipped 2026-06-23</span>
                      </td>
                    </tr>
                    <tr>
                      <td>P0-B</td>
                      <td>Intune YAML profile + executor selector extraction + unit tests</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagOrange}`}>Pending</span>
                      </td>
                    </tr>
                    <tr>
                      <td>P1</td>
                      <td>Delete 18 disabled @mcp.tool() dead code + strict mode retry refreshes context</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagOrange}`}>Pending</span>
                      </td>
                    </tr>
                    <tr>
                      <td>P1-E</td>
                      <td>BuildDomDiagnosticClue → YAML data-driven (refactor, low priority)</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagOrange}`}>Pending</span>
                      </td>
                    </tr>
                    <tr>
                      <td>P2</td>
                      <td>UPS audit-dom + UPS-Refactoring-Spec + Flow domain tool unit tests</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagOrange}`}>Pending</span>
                      </td>
                    </tr>
                    <tr>
                      <td>P3</td>
                      <td>Executor internal 4-stage pipeline refactor + sample_code → Python function</td>
                      <td>
                        <span className={`${styles.tag} ${styles.tagOrange}`}>Deferred</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 8: L2 Self-Heal Radar — Three-Layer Self-Healing Architecture
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'self-heal-radar' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-satellite-dish" /> P7 · Self-Heal Radar
              </div>
              <h1>
                L2 Self-Heal Radar
                <br />
                Three-Layer Self-Healing Architecture
              </h1>
              <p className={styles.heroDesc}>
                A radar that scans every step, routes failures to the right heal strategy, and
                aggregates capability gaps for observability. The radar comprises 5 DebugInfo
                categories that surface in the case detail drawer under the "L2 Self-Heal Radar" tab.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Three-Layer Architecture Flow ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-layer-group" />
                </div>
                <div>
                  <h2>Three-Layer Architecture</h2>
                  <p>From pre-route robustness to in-run self-healing to post-run observability.</p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <pre
                  style={{
                    background: '#0d1117',
                    color: '#c9d1d9',
                    padding: '20px',
                    borderRadius: '8px',
                    overflowX: 'auto',
                    fontSize: '12px',
                    lineHeight: '1.6',
                  }}
                >
{`┌─ L1  Robustness Layer (pre-routing) ────────────────────────────┐
│                                                                  │
│  IntentHint.Label ──► EAD Table Query                           │
│    │                                                             │
│    ├─ HIT  ──► Hard-override label → use EAD ActualLabel         │
│    └─ MISS ──► Fall through to LLM routing                      │
│                                                                  │
│  Output: resolved label (or original) → Builder selection       │
│  DebugInfo: EADEvent (hit / hard-override / miss)                │
└──────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─ L2  Self-Heal Radar (in-run self-healing) ─────────────────────┐
│                                                                  │
│  ┌─ Step Execute ─┐    fail    ┌─ HealSignal Capture ─┐         │
│  │  LLM Agent →   │ ────────► │  audit_dom / collect   │         │
│  │  Builder →     │           │  → HasModal / HasForm  │         │
│  │  Playwright    │           │  / AntSelect / Skeleton│         │
│  └────────────────┘           │  / Table / Checkbox    │         │
│         │                     └───────────┬────────────┘         │
│         │                                 │                      │
│         │ failed                          ▼                      │
│         ▼                       ┌─ HealRouter.Classify ─┐        │
│  ┌─ HealRouter ────────────────►│  signal + action +     │        │
│  │  Strategy decision           │  errorMsg + IntentHint │        │
│  └──────────────┬───────────────┘  → rootCauseCode       │        │
│                 │                  └───────────┬──────────┘        │
│     ┌───────────┴────────────┐               │                    │
│     ▼                        ▼               ▼                    │
│  AutoHealScript         DefaultRetry     LmslReRoute              │
│  (inject preamble +     (LLM regenerates (route error             │
│   rerun original)        script, no       self-heal same          │
│                          preamble)        run)                    │
│     │                        │               │                    │
│     └──────────┬─────────────┘               │                    │
│                ▼                             │                    │
│        Retry 1 time ◄────────────────────────┘                    │
│           │                                                      │
│     ┌─────┴─────┐                                                │
│     ▼           ▼                                                │
│   PASS        FAIL ──► Step FAILED (stop subsequent steps)       │
│                                                                  │
│  DebugInfo: HealSignal (every step post-verify)                  │
│             HealRouter (retry path only)                         │
│             StepSummary (passed / failed)                        │
└──────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─ L3  Observability & Gap Aggregation (post-run) ────────────────┐
│                                                                  │
│  Every step failure ──► CapabilityGapEntity table                │
│    │                                                             │
│    ├─ aggregate by (Project, Context, Action, TargetType)        │
│    ├─ occurrenceCount++                                          │
│    └─ count >= 3 ──► ALERT (Severity=Warn)                       │
│                                                                  │
│  Control Inspector (inspect_control):                            │
│    On failure, probe the target control by label, walk up DOM    │
│    to identify container (popconfirm / modal / form / table),    │
│    output suggested_locator → written to CapabilityGap DebugInfo │
│                                                                  │
│  DebugInfo: CapabilityGap (every failure, with ControlProbe)     │
│  Frontend:  "L2 Self-Heal Radar" tab in DebugInfo drawer         │
└──────────────────────────────────────────────────────────────────┘`}
                </pre>
              </div>
            </div>

            {/* ─── Section 2: L1 Robustness Layer ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <h2>L1 — Robustness Layer (Pre-Routing)</h2>
                  <p>Fast-path selector override before LLM routing even starts.</p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <Collapsible title="How EAD (Element Alias Dictionary) works" defaultOpen>
                  <p>
                    Before the LLM agent is invoked, the executor queries the EAD table using the
                    step's <code>IntentHint.Label</code> + <code>ProjectId</code> + <code>Context</code>.
                    If a record exists, the label is hard-overridden to the EAD <code>ActualLabel</code>,
                    which maps to a known-good selector. This avoids the LLM entirely for known
                    elements — faster and more deterministic.
                  </p>
                  <ul>
                    <li>
                      <strong>HIT:</strong> EAD record found → hard-override label → builder uses the
                      resolved selector.
                    </li>
                    <li>
                      <strong>MISS:</strong> No EAD record → fall through to LLM routing (L2).
                    </li>
                    <li>
                      <strong>DebugInfo:</strong> An <code>EADEvent</code> entry is written for every
                      step (hit / hard-override / miss), so you can see which steps bypassed the LLM.
                    </li>
                  </ul>
                </Collapsible>
              </div>
            </div>

            {/* ─── Section 3: L2 Self-Heal Radar ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-satellite-dish" />
                </div>
                <div>
                  <h2>L2 — Self-Heal Radar (In-Run Self-Healing)</h2>
                  <p>Capture DOM signals, classify root cause, pick a heal strategy, retry once.</p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <Collapsible title="HealSignal — DOM signal capture" defaultOpen>
                  <p>
                    After each step's verification succeeds, <code>McpCollectHealSignal</code> captures
                    a lightweight DOM snapshot (under 300ms): does the page have a modal, a form, Ant
                    Design selects, skeleton loaders, tables, checkboxes? This signal is fed to the next
                    step's HealRouter if that step fails.
                  </p>
                  <p>
                    <strong>Instrumentation fix (P7):</strong> HealSignal is now written to DebugInfo for
                    <em> every step's </em> post-verify (not just Step 1), so the radar tab shows the
                    full signal timeline.
                  </p>
                </Collapsible>

                <Collapsible title="HealRouter — Strategy classification" defaultOpen>
                  <p>
                    When a step fails, <code>HealRouter.Classify</code> combines the HealSignal, step
                    action, error message, and IntentHint to produce a <code>rootCauseCode</code> and a{' '}
                    <code>HealStrategy</code>:
                  </p>
                  <ul>
                    <li>
                      <strong>AutoHealScript:</strong> Inject a preamble (e.g. close modal, expand
                      dropdown, wait for skeleton to hide) then re-run the original script.
                    </li>
                    <li>
                      <strong>DefaultRetry:</strong> Discard the failed script; let the LLM regenerate a
                      fresh script (no preamble).
                    </li>
                    <li>
                      <strong>LmslReRoute:</strong> The LLM routed to the wrong builder — re-route within
                      the same run (no need for Run #2).
                    </li>
                  </ul>
                  <p>
                    <strong>Smart preamble guard (P7):</strong> <code>IsTableOrCheckboxAction</code> and{' '}
                    <code>IsTextInputAction</code> skip the dropdown-expand preamble for steps that
                    don't need it (table checkboxes, text inputs inside popconfirms), preventing the
                    preamble from opening the wrong dropdown and blocking the real target.
                  </p>
                </Collapsible>

                <Collapsible title="StepSummary — per-step outcome">
                  <p>
                    Every step writes a <code>StepSummary</code> entry with its final status (passed /
                    failed), the routed tool, the heal strategy used (if any), and the root cause code.
                    This is the "executive summary" of the radar — one row per step.
                  </p>
                </Collapsible>
              </div>
            </div>

            {/* ─── Section 4: L3 Observability ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-chart-line" />
                </div>
                <div>
                  <h2>L3 — Observability &amp; Gap Aggregation</h2>
                  <p>Aggregate failures into capability gaps; probe the actual control's DOM context.</p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <Collapsible title="CapabilityGap — failure aggregation" defaultOpen>
                  <p>
                    Every step failure is reported to <code>CapabilityGapEntity</code>, aggregated by the
                    tuple <code>(Project, Context, Action, TargetType)</code>. When{' '}
                    <code>occurrenceCount &gt;= 3</code>, the gap escalates to <code>Severity=Warn</code>{' '}
                    (an ALERT). Below the threshold, it stays <code>Severity=Info</code> but is still
                    visible in the radar.
                  </p>
                  <p>
                    <strong>Instrumentation fix (P7):</strong> CapabilityGap DebugInfo is now written on{' '}
                    <em>every</em> failure (not just when the threshold is reached), so you can see
                    emerging gaps before they become alerts.
                  </p>
                </Collapsible>

                <Collapsible title="Control Inspector (inspect_control) — targeted DOM probe" defaultOpen>
                  <p>
                    A CapabilityGap entry used to contain only the error pattern (first 80 chars of the
                    error message) — useless for diagnosing "the input is inside a popconfirm, not a
                    form". The new <code>inspect_control</code> MCP tool fixes this:
                  </p>
                  <ol>
                    <li>
                      <strong>Locate the target</strong> by the step's label, trying 5 strategies in
                      priority order: placeholder match → aria-label match →{' '}
                      <code>label[for]→input</code> → <code>label&gt;input</code> → text match (smallest
                      matching leaf element).
                    </li>
                    <li>
                      <strong>Walk up the DOM</strong> (max 5 ancestors), collecting each ancestor's tag,
                      class, role, and child control counts (inputs / buttons / selects / checkboxes).
                    </li>
                    <li>
                      <strong>Classify the container</strong> — popconfirm / popover / modal / drawer /
                      form / table / dropdown — by matching ancestor class names.
                    </li>
                    <li>
                      <strong>Suggest a locator</strong> scoped to the detected container, e.g.{' '}
                      <code>.ant-popconfirm:visible input.name-input</code>.
                    </li>
                  </ol>
                  <p>
                    The probe result is appended to the CapabilityGap DebugInfo entry's{' '}
                    <code>sampleError</code> as a <code>[ControlProbe]</code> line, giving you the exact
                    DOM context of the failure.
                  </p>
                </Collapsible>
              </div>
            </div>

            {/* ─── Section 4.5: Radar Core Purpose — Why CapabilityGapEntity Exists ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-bullseye" />
                </div>
                <div>
                  <h2>Radar Core Purpose — Why CapabilityGapEntity Exists</h2>
                  <p>
                    The ultimate goal of the radar: <strong>batch-guide template expansion</strong> based
                    on aggregated gap data.
                  </p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <div
                  style={{
                    background: '#fff8e1',
                    border: '1px solid #ffe082',
                    borderRadius: '8px',
                    padding: '16px',
                    marginBottom: '16px',
                  }}
                >
                  <p style={{ margin: '0 0 8px 0' }}>
                    <strong>One-line summary:</strong> The <code>CapabilityGapEntity</code> table is the
                    radar's memory. It records <em>which (Project, Context, Action, TargetType)</em>{' '}
                    combinations the current template library <strong>cannot handle</strong>. When the
                    same gap accumulates (≥ 3 occurrences), it becomes an ALERT — a signal that a new
                    template or a new locator strategy is needed.
                  </p>
                </div>

                <Collapsible title="The feedback loop: gap → template expansion" defaultOpen>
                  <p>
                    The radar is not just an observability tool. Its core business value is a closed
                    feedback loop:
                  </p>
                  <pre
                    style={{
                      background: '#1e1e2e',
                      color: '#cdd6f4',
                      padding: '16px',
                      borderRadius: '8px',
                      fontSize: '12px',
                      overflowX: 'auto',
                      margin: '12px 0',
                    }}
                  >{`┌──────────────────────────────────────────────────────────────────┐
│  RADAR → TEMPLATE EXPANSION FEEDBACK LOOP                        │
│                                                                  │
│  Step fails                                                      │
│    │                                                             │
│    ├─► CapabilityGapEntity (Project, Context, Action, TargetType)│
│    │     occurrenceCount++  →  ≥3 becomes ALERT                  │
│    │                                                             │
│    ├─► inspect_control probes the failed control's DOM           │
│    │     → container_type (popconfirm / modal / form / table)    │
│    │     → suggested_locator (e.g. .ant-popconfirm input.xxx)    │
│    │                                                             │
│    └─► Human / AI reviews the ALERT entries                      │
│          │                                                       │
│          ├─► If container not supported by template              │
│          │     → add a new strategy to form_template.py.tpl      │
│          │       (e.g. Strategy E3: ant-popconfirm input)        │
│          │                                                       │
│          ├─► If locator strategy is too broad (false match)      │
│          │     → narrow the locator                              │
│          │       (e.g. [aria-labelledby] → input[aria-labelledby])│
│          │                                                       │
│          └─► If probe (reverse-match) is too loose               │
│                → tighten confidence threshold                   │
│                  (e.g. prefix_match confidence < 0.85 → skip)    │
│                                                                  │
│  Next run: template handles the gap → occurrenceCount resets    │
└──────────────────────────────────────────────────────────────────┘`}</pre>
                </Collapsible>

                <Collapsible title="Real example: Step12 'Add Configure Template' gap" defaultOpen>
                  <p>
                    This case study shows how the radar guides template expansion in practice:
                  </p>
                  <table
                    style={{
                      width: '100%',
                      borderCollapse: 'collapse',
                      fontSize: '13px',
                      marginBottom: '12px',
                    }}
                  >
                    <thead>
                      <tr style={{ background: '#f6f8fa', textAlign: 'left' }}>
                        <th style={{ padding: '8px', borderBottom: '2px solid #d0d7de' }}>Stage</th>
                        <th style={{ padding: '8px', borderBottom: '2px solid #d0d7de' }}>What happened</th>
                        <th style={{ padding: '8px', borderBottom: '2px solid #d0d7de' }}>
                          Radar output
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>1. Fail</td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          Step12 fill input in popconfirm — locator matched tabpanel, not input
                        </td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          CapabilityGap count=4 (ALERT)
                        </td>
                      </tr>
                      <tr>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>2. Probe</td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          inspect_control found popconfirm not in form-item — container=popconfirm
                        </td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          [ControlProbe] container=popconfirm suggested_locator=...
                        </td>
                      </tr>
                      <tr>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>3. Diagnose</td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          Root cause: Strategy B <code>[aria-labelledby]:has-text</code> matched
                          tabpanel; Strategy 3 prefix_match "add" → "Add Video"
                        </td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          Error pattern in sampleError
                        </td>
                      </tr>
                      <tr>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>4. Expand</td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          Added Strategy E3 (popconfirm input); narrowed Strategy B to{' '}
                          <code>input[aria-labelledby]</code>; raised probe confidence threshold to 0.85
                        </td>
                        <td style={{ padding: '8px', borderBottom: '1px solid #d0d7de' }}>
                          Template updated
                        </td>
                      </tr>
                      <tr>
                        <td style={{ padding: '8px' }}>5. Verify</td>
                        <td style={{ padding: '8px' }}>
                          Next run: Strategy E3 finds the popconfirm input → step passes → gap stops
                          accumulating
                        </td>
                        <td style={{ padding: '8px' }}>occurrenceCount stabilizes</td>
                      </tr>
                    </tbody>
                  </table>
                </Collapsible>

                <Collapsible title="How to read the CapabilityGapEntity table for batch expansion">
                  <p>When reviewing accumulated gaps for template expansion:</p>
                  <ol>
                    <li>
                      <strong>Group by TargetType + Action</strong> — gaps with the same{' '}
                      <code>(Context, Action, TargetType)</code> but different labels indicate a{' '}
                      <em>structural</em> gap (the template doesn't handle that container type at all).
                    </li>
                    <li>
                      <strong>Check the [ControlProbe] line</strong> in <code>sampleError</code> — it
                      tells you the container type (popconfirm / modal / drawer / table). If the
                      container is not in the template's strategy list, add it.
                    </li>
                    <li>
                      <strong>Check the suggested_locator</strong> — if it looks correct but the step
                      still fails, the issue is in the execution logic (e.g. click intercepted by
                      overlay), not the locator strategy.
                    </li>
                    <li>
                      <strong>Count trend</strong> — if <code>occurrenceCount</code> keeps rising after
                      a template fix, the fix didn't work; if it stabilizes or drops, the gap is closed.
                    </li>
                  </ol>
                </Collapsible>
              </div>
            </div>

            {/* ─── Section 5: DebugInfo Category Reference ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-table" />
                </div>
                <div>
                  <h2>DebugInfo Category Reference</h2>
                  <p>The 5 categories that populate the "L2 Self-Heal Radar" tab.</p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
                  <thead>
                    <tr style={{ background: '#f6f8fa', textAlign: 'left' }}>
                      <th style={{ padding: '10px', borderBottom: '2px solid #d0d7de' }}>Category</th>
                      <th style={{ padding: '10px', borderBottom: '2px solid #d0d7de' }}>Layer</th>
                      <th style={{ padding: '10px', borderBottom: '2px solid #d0d7de' }}>
                        When Written
                      </th>
                      <th style={{ padding: '10px', borderBottom: '2px solid #d0d7de' }}>Severity</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        <strong>EADEvent</strong>
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>L1</td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Every step (hit / hard-override / miss)
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>Info</td>
                    </tr>
                    <tr>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        <strong>HealSignal</strong>
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>L2</td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Step 1 pre-collect + every step post-verify
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>Info</td>
                    </tr>
                    <tr>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        <strong>HealRouter</strong>
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>L2</td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Retry path only (step failed)
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>Info</td>
                    </tr>
                    <tr>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        <strong>StepSummary</strong>
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>L2</td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Every step (passed / failed)
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Info (passed) / Warn (failed)
                      </td>
                    </tr>
                    <tr>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        <strong>CapabilityGap</strong>
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>L3</td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Every step failure (+ ControlProbe)
                      </td>
                      <td style={{ padding: '10px', borderBottom: '1px solid #d0d7de' }}>
                        Info (&lt;3) / Warn (&gt;=3)
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 6: Frontend Filtering ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-filter" />
                </div>
                <div>
                  <h2>Frontend Filtering — Why the Tab Count Mismatched the List</h2>
                  <p>A known pitfall: Info-severity entries are hidden by default.</p>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <Collapsible title="The showInfo filter and the healRadar exception">
                  <p>
                    The DebugInfo drawer hides <code>Severity=Info</code> entries by default (the{' '}
                    <code>showInfo</code> toggle is off). Since all 5 radar categories default to{' '}
                    <code>Severity=Info</code>, the tab badge counted the raw entries (e.g. "9") while
                    the list below was empty — a count/list mismatch.
                  </p>
                  <p>
                    <strong>Fix:</strong> The filter now skips <code>showInfo</code> for the{' '}
                    <code>healRadar</code> group — radar Info entries are core decision signals, not
                    noise, and must always render.
                  </p>
                </Collapsible>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 11: Recorder V3 — Interactive Case Recorder Architecture
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'recorder' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-video" /> V3.0 · Active Pause &amp; Recording
              </div>
              <h1>
                Interactive Case Recorder
                <br />
                V3.0 Architecture &amp; V6 Connection
              </h1>
              <p className={styles.heroDesc}>
                The Interactive Case Recorder lets users step in when a case fails or pauses,
                record the corrective actions in-browser, and feed those steps back into the test
                case. V3.0 introduces <strong>active pause</strong>, a formal state machine, and
                full mixing of recorded steps with hand-written ones. This tab documents the
                state machine, the 5 recorder endpoints, the pause+failure conflict resolution,
                and how V6 (IntentHint Schema, post-step Task.Run, TemplateHash) connects to
                recorded steps.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}>
                  <i className="fas fa-calendar" /> Updated 2026-07
                </span>
                <span className={`${styles.tag} ${styles.tagGreen}`}>
                  <i className="fas fa-users" /> 1 PO · 2 BA · Architecture Team
                </span>
                <span className={`${styles.tag} ${styles.tagPurple}`}>
                  <i className="fas fa-code-branch" /> V3.0: active pause + no-source steps
                </span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: V3.0 Active Pause Feature ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-pause-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V3.0 Active Pause Feature</div>
                  <div className={styles.sectionSubtitle}>
                    User-initiated pause, in addition to the existing failure-triggered recording
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Two trigger paths into Recording state</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// Path A — Failure-triggered (v1.0+)
step execution fails
  -> OrchestratorStepExecutor.NotifyCasePausedAsync(runGuid, stepNo, reason, "Failure")
  -> RecordingCoordinator transitions to Recording
  -> RecordingWaiter.WaitAsync blocks the Orchestrator

// Path B — User-initiated pause (v3.0)
frontend POST /api/recording/pause/{runGuid}
  -> RecordingCoordinator sets _pauseRequested = true
  -> OrchestratorStepExecutor checks IsPauseRequested at next step boundary
  -> enters Recording state with triggerType = Pause`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    Both paths converge on the same Recording state. The{' '}
                    <code>triggerType</code> (<code>&apos;Failure&apos;</code> vs{' '}
                    <code>&apos;Pause&apos;</code>) is preserved so the frontend can show the
                    right message in the recorder dialog.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Frontend polling &amp; dialog rendering</div>
                <div className={styles.cardBody}>
                  <ul className={styles.checklist}>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        Frontend polls <code>GET /api/recording/status/&#123;runGuid&#125;</code> every
                        60 seconds.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        When status returns <code>Recording</code>, the recorder dialog opens.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <code>triggerType = &apos;Failure&apos;</code> shows{' '}
                        <strong>&apos;Step N Failed&apos;</strong>;{' '}
                        <code>triggerType = &apos;Pause&apos;</code> shows{' '}
                        <strong>&apos;Case Paused&apos;</strong>.
                      </span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>

            {/* ─── Section 2: RecordingCoordinator + RecordingWaiter State Machine ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>
                    RecordingCoordinator + RecordingWaiter State Machine
                  </div>
                  <div className={styles.sectionSubtitle}>
                    Two Singletons coordinate per-runGuid state and Orchestrator blocking
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>State machine</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`(no state)
    |
    |  NotifyCasePausedAsync(runGuid, stepNo, reason, triggerType)
    v
+--------------+
|   Recording  |  <- Orchestrator enters this state, RecordingWaiter.WaitAsync blocks
+------+-------+
       |  Frontend POST /api/recording/start/{runGuid}
       v
+----------------------+
| RecordingInProgress  |  <- User is actively recording in-browser
+------+---------------+
       |  Frontend POST /api/recording/stop/{runGuid}
       v
+-----------------------+
| RecordingCompleted    |  <- RecordingWaiter.SetSignal wakes Orchestrator
+------+----------------+
       |  Orchestrator fetches steps and resumes
       v
   (no state)`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#722ed1' }}>
                    A
                  </div>
                  <div className={styles.principleTitle}>RecordingCoordinator</div>
                  <div className={styles.principleDesc}>
                    A <code>Singleton</code> service. Manages the state transitions shown above
                    via <code>ConcurrentDictionary&lt;runGuid, RecordingState&gt;</code>. Each
                    runGuid has its own independent state entry, so 3 concurrent recordings do
                    not pollute each other.
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#13c2c2' }}>
                    B
                  </div>
                  <div className={styles.principleTitle}>RecordingWaiter</div>
                  <div className={styles.principleDesc}>
                    A <code>Singleton</code> service. Uses{' '}
                    <code>TaskCompletionSource&lt;bool&gt;</code> stored in{' '}
                    <code>ConcurrentDictionary&lt;runGuid, TCS&gt;</code> for per-runGuid signal
                    sync. <code>WaitAsync</code> blocks the Orchestrator;{' '}
                    <code>SetSignal</code> (called by the stop endpoint) wakes it up.
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why both Singletons use ConcurrentDictionary</div>
                  Three concurrent recordings are supported. Each runGuid gets its own dictionary
                  entry in both <code>RecordingCoordinator</code> and <code>RecordingWaiter</code>,
                  so state and signals never cross between runs. Cleanup happens when the
                  Orchestrator resumes and the entry is removed.
                </div>
              </div>
            </div>

            {/* ─── Section 3: TestCaseRunStatus.Recording = 5 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-hashtag" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>TestCaseRunStatus.Recording = 5</div>
                  <div className={styles.sectionSubtitle}>
                    An independent enum value, not equal to Running
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>AutoJob query behavior</div>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Query</th>
                        <th>Filter</th>
                        <th>Includes Recording?</th>
                        <th>Implication</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>AutoJob scheduling</td>
                        <td><code>RunStatus == Running</code></td>
                        <td>No</td>
                        <td>Recording cases are NOT picked up by AutoJob</td>
                      </tr>
                      <tr>
                        <td>AutoJob concurrency counter</td>
                        <td><code>Running + Recording</code></td>
                        <td>Yes</td>
                        <td>Recording cases still occupy a browser session</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-bug ${styles.insightIcon}`} style={{ color: '#cf1322' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Pitfall: Recording cases count toward concurrency</div>
                  A Recording case does not block AutoJob scheduling (good), but it DOES count
                  toward the concurrency limit. If 3 sessions are all in Recording, no new Running
                  cases will be scheduled even though the scheduler query returns no candidates
                  from the Recording set.
                </div>
              </div>
            </div>

            {/* ─── Section 4: Pause + Failure Conflict ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Pause + Failure Conflict (Failure Priority)</div>
                  <div className={styles.sectionSubtitle}>
                    When a pause is requested and a step fails simultaneously, failure wins
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Resolution flow</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// Scenario: _pauseRequested is true AND step fails
// (e.g., user clicked pause during step N, but step N already errored)

if (stepFailed && _pauseRequested) {
    // Failure takes priority
    ClearPauseRequest(runGuid);          // clear the pause flag
    NotifyCasePausedAsync(runGuid, stepNo, reason, triggerType: "Failure");
    // Frontend dialog shows "Step N Failed" (not "Case Paused")
}`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    Rationale: a failure needs <strong>immediate user attention</strong> — the
                    user must see what went wrong and record a corrective path. A pause can wait
                    until the next step boundary; a failure cannot. By clearing the pause request
                    and entering Recording with <code>triggerType = &apos;Failure&apos;</code>,
                    the frontend shows the right dialog and the Orchestrator blocks at the
                    correct step.
                  </p>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why not the other way around?</div>
                  If pause won, the user would see &apos;Case Paused&apos; for a step that
                  actually failed, then click &apos;resume&apos; and immediately hit the same
                  failure. Failure priority ensures the user lands in the recorder with the
                  failure context already visible.
                </div>
              </div>
            </div>

            {/* ─── Section 5: Recorded Steps (No source Field, V3.0) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-list-ol" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Recorded Steps (No source Field, V3.0)</div>
                  <div className={styles.sectionSubtitle}>
                    Recorded steps are fully mixed with hand-written steps — no marker, no special handling
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Before vs After — step provenance</div>
                <div className={styles.cardBody}>
                  <div className={styles.comparison}>
                    <div className={styles.comparisonBad}>
                      <div className={styles.comparisonLabelBad}>BEFORE (v2.x)</div>
                      <div className={styles.codeBlock} style={{ margin: 0 }}>
                        <pre style={{ margin: 0 }}>{`TestStepComplete[i] = {
  action: "...",
  source: "recorded"  // <- marker field
}

// Recorded steps were distinguishable
// from hand-written ones. Different
// code paths, different rendering.`}</pre>
                      </div>
                    </div>
                    <div className={styles.comparisonGood}>
                      <div className={styles.comparisonLabelGood}>AFTER (v3.0)</div>
                      <div className={styles.codeBlock} style={{ margin: 0 }}>
                        <pre style={{ margin: 0 }}>{`TestStepComplete[i] = {
  action: "...",
  // no source field
}

// Recorded and hand-written steps are
// indistinguishable. Same code paths,
// same rendering, same execution.`}</pre>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>Frontend insertion logic</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// handleAddRecordedSteps (frontend)
//   -> insertRecordedStepsIntoCases (pure function, extracted from useStepEditor.ts)
//
// Insertion position: AFTER the failed/paused step
// Renumbering: case-internal step_no is re-numbered 1-based after insertion
//
// Example: case has 5 steps, step 3 paused, user records 2 corrective steps
//   Before: [1, 2, 3(pause), 4, 5]
//   After:  [1, 2, 3(pause), 3a, 3b, 6, 7]  // step_no renumbered to [1,2,3,4,5,6,7]`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    The pure function <code>insertRecordedStepsIntoCases</code> was extracted
                    from <code>useStepEditor.ts</code> specifically so it could be unit-tested
                    in isolation. It takes the current case list, the failed/paused step index,
                    and the recorded step list, and returns a new case list with re-numbered{' '}
                    <code>step_no</code>.
                  </p>
                </div>
              </div>
            </div>

            {/* ─── Section 6: MCP End JS Injection ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-syringe" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>MCP End JS Injection</div>
                  <div className={styles.sectionSubtitle}>
                    How the recorder listens to in-browser user actions
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>CDP + page.expose_function (CSP-immune)</div>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`# MCP tools: start_recording / stop_recording
# Mechanism: page.expose_function + CDP (Chrome DevTools Protocol) channel

# 1. expose_function creates a JS bridge the page can call
await page.expose_function("__recorder_capture", (event) => {
    # event = { type: "click"|"input"|"navigate", target: {...}, value: ... }
    ...
})

# 2. CDP injects the listener script (bypasses CSP)
#    CDP Runtime.evaluate runs in the page context without CSP restrictions
await cdp_session.send("Runtime.evaluate", {
    expression: listener_script,
    includeCommandLineAPI: True,
})

# 3. User actions fire the listener -> __recorder_capture -> MCP accumulates events`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    Because the listener is injected via CDP (not via a page script tag),
                    Content-Security-Policy does not block it. This is critical for sites with
                    strict CSPs (e.g., <code>script-src &apos;self&apos;</code>) where a normal
                    injected script would be refused.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>NL conversion pipeline</div>
                <div className={styles.cardBody}>
                  <ul className={styles.checklist}>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>LLM first:</strong> the captured event sequence is sent to the
                        LLM to produce natural-language step descriptions.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        <strong>Rule engine fallback:</strong> if the LLM call fails or times
                        out, a rule-based converter (<code>nl_converter.py</code>) produces a
                        best-effort description from the event structure.
                      </span>
                    </li>
                    <li className={styles.checkItem}>
                      <span className={`${styles.checkIcon} ${styles.checkPass}`}>
                        <i className="fas fa-check" />
                      </span>
                      <span>
                        Output is a <code>TestStepComplete</code> entry with an{' '}
                        <code>intent_hint</code> — the same shape as hand-written steps.
                      </span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>

            {/* ─── Section 7: _isRecordingCompleted Flag ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-flag-checkered" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>_isRecordingCompleted Flag</div>
                  <div className={styles.sectionSubtitle}>
                    Prevents duplicate recording within a single case run
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <div className={styles.codeBlock}>
                    <pre style={{ margin: 0 }}>{`// OrchestratorStepExecutor (per-run instance field)
private bool _isRecordingCompleted = false;

// After recording succeeds and steps are fetched:
_isRecordingCompleted = true;

// At the next failure/pause boundary:
if (_isRecordingCompleted) {
    // do NOT enter Recording state again — fall through to normal failure handling
    // (retry via HealRouter, or mark step as failed)
}`}</pre>
                  </div>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    Without this flag, a case that fails again after a successful recording
                    would re-enter the Recording state, blocking the Orchestrator a second time
                    and confusing the user (the recorder dialog would pop up again for a case
                    they already &apos;fixed&apos;). The flag ensures{' '}
                    <strong>at most one recording per case run</strong>.
                  </p>
                </div>
              </div>
            </div>

            {/* ─── Section 8: Recorder API (5 Endpoints) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-plug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Recorder API (5 Endpoints)</div>
                  <div className={styles.sectionSubtitle}>
                    The backend surface the frontend and Orchestrator use to drive recording
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Method</th>
                        <th>Endpoint</th>
                        <th>Purpose</th>
                        <th>State Transition</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>POST</code></td>
                        <td><code>/api/recording/start/&#123;runGuid&#125;</code></td>
                        <td>Frontend clicks &apos;Start Recording&apos;</td>
                        <td>to RecordingInProgress</td>
                      </tr>
                      <tr>
                        <td><code>POST</code></td>
                        <td><code>/api/recording/stop/&#123;runGuid&#125;</code></td>
                        <td>Frontend clicks &apos;Complete Recording&apos;</td>
                        <td>to RecordingCompleted + SetSignal wakes Orchestrator</td>
                      </tr>
                      <tr>
                        <td><code>POST</code></td>
                        <td><code>/api/recording/pause/&#123;runGuid&#125;</code></td>
                        <td>Frontend clicks &apos;Pause&apos; (v3.0)</td>
                        <td>Sets <code>_pauseRequested = true</code></td>
                      </tr>
                      <tr>
                        <td><code>GET</code></td>
                        <td><code>/api/recording/status/&#123;runGuid&#125;</code></td>
                        <td>Frontend polls (60s interval)</td>
                        <td>Returns current state + triggerType</td>
                      </tr>
                      <tr>
                        <td><code>GET</code></td>
                        <td><code>/api/recording/steps/&#123;runGuid&#125;</code></td>
                        <td>Orchestrator fetches recorded steps after wake-up</td>
                        <td>Returns step list (inserted into TestStepComplete)</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* ─── Section 9: V6 Connection ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-link" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V6 Connection</div>
                  <div className={styles.sectionSubtitle}>
                    How V6 enhancements (IntentHint Schema, post-step Task.Run, TemplateHash) interact with recorded steps
                  </div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#fa8c16' }}>
                    P1
                  </div>
                  <div className={styles.principleTitle}>IntentHint Schema Validation</div>
                  <div className={styles.principleDesc}>
                    V6 P1 validates every step&apos;s <code>intent_hint</code> against a strict
                    schema. Recorded steps are NOT exempt — if the recording pipeline produces a
                    malformed <code>intent_hint</code> (missing <code>action</code>, wrong{' '}
                    <code>target_type</code>, etc.), schema validation fails fast and the step is
                    rejected before execution. This catches NL-conversion bugs early.
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#1890ff' }}>
                    P2
                  </div>
                  <div className={styles.principleTitle}>Post-Step Task.Run (Async Side Effects)</div>
                  <div className={styles.principleDesc}>
                    V6 P2 moves non-critical side effects (CapabilityLearned upsert, RunHistory
                    update, DebugInfo writes) off the critical path via{' '}
                    <code>Task.Run</code>. This applies to recorded steps too — the{' '}
                    <code>CapabilityLearned.UpsertAsync</code> call that sediments a recorded
                    step&apos;s intent runs in the background, so the next step is not blocked by
                    DB writes.
                  </div>
                </div>
                <div className={styles.principleCard}>
                  <div className={styles.principleNumber} style={{ background: '#52c41a' }}>
                    P5
                  </div>
                  <div className={styles.principleTitle}>TemplateHash Inclusion</div>
                  <div className={styles.principleDesc}>
                    V6 P5 stamps every CapabilityLearned record with the current{' '}
                    <code>TemplateHash</code>. When a recorded step sediments to{' '}
                    <code>CapabilityLearned</code> (via <code>UpsertAsync</code>), the hash of
                    the template that rendered its script is included. If the template changes
                    later, stale recorded-step capabilities are detected by hash mismatch and
                    re-evaluated.
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Recorded steps are first-class citizens</div>
                  V6 does not branch on step provenance. Whether a step came from the LLM
                  standardization phase or from the recorder, the same schema validation,
                  async side-effect dispatch, and template-hash stamping apply. This is the
                  direct consequence of v3.0 removing the <code>source</code> field.
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default ContextCapture;
