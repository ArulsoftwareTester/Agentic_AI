import { useState } from 'react';
import styles from './index.module.less';

/* ═══════════════════════════════════════════════════════════════════════════
 *  McpGuide.tsx — Engineering Knowledge Hub
 *  Two documents:
 *    1. MCP Tool Self-Healing & Semantic Definition Guide
 *    2. Error Context Is Information — Intelligent Failure Analysis
 *
 *  Reviewed by: 1 PM · 2 BAs · 3 Architects · 2 Test Experts
 * ═══════════════════════════════════════════════════════════════════════════ */

// ─── Collapsible Component ───
const Collapsible = ({ title, children, defaultOpen = false }: { title: string; children: React.ReactNode; defaultOpen?: boolean }) => {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={styles.collapsible}>
      <div className={styles.collapsibleHeader} onClick={() => setOpen(!open)}>
        <span>{title}</span>
        <i className={`fas fa-chevron-down ${styles.collapsibleArrow} ${open ? styles.collapsibleArrowOpen : ''}`} />
      </div>
      {open && <div className={styles.collapsibleBody}>{children}</div>}
    </div>
  );
};

// ─── Tab Switch ───
type TabKey = 'executor-architecture' | 'mcp-tools' | 'error-context' | 'placeholder-safety' | 'script-trimming' | 'tool-refactoring' | 'scan-locator-config' | 'probe-mechanism' | 'verify-engine' | 'lmsl-memory' | 'nvr-cascade' | 'prefetch-pipeline' | 'v6-v7-concepts';

const McpGuide = () => {
  const [activeTab, setActiveTab] = useState<TabKey>('executor-architecture');

  return (
    <div className={styles.guidePage}>
      {/* ─── Top Navigation ─── */}
      <div className={styles.topNav}>
        <div className={styles.topNavInner}>
          <div className={styles.topNavBrand}>
            <i className="fas fa-book-open" />
            Engineering Knowledge Hub
          </div>
          <div className={styles.topNavTabs}>
            <button
              className={`${styles.topNavTab} ${activeTab === 'executor-architecture' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('executor-architecture')}
            >
              <i className="fas fa-cubes" style={{ marginRight: 6 }} />Executor Architecture
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'mcp-tools' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('mcp-tools')}
            >
              <i className="fas fa-magic" style={{ marginRight: 6 }} />MCP Tool Self-Healing
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'error-context' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('error-context')}
            >
              <i className="fas fa-search-plus" style={{ marginRight: 6 }} />Error Context Analysis
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'placeholder-safety' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('placeholder-safety')}
            >
              <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />Placeholder Safety
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'script-trimming' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('script-trimming')}
            >
              <i className="fas fa-cut" style={{ marginRight: 6 }} />Script Trimming
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'tool-refactoring' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('tool-refactoring')}
            >
              <i className="fas fa-cogs" style={{ marginRight: 6 }} />Tool Refactoring Principles
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'scan-locator-config' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('scan-locator-config')}
            >
              <i className="fas fa-file-alt" style={{ marginRight: 6 }} />Scan &amp; Locator Config
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'probe-mechanism' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('probe-mechanism')}
            >
              <i className="fas fa-search" style={{ marginRight: 6 }} />Probe Mechanism
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'verify-engine' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('verify-engine')}
            >
              <i className="fas fa-shield-halved" style={{ marginRight: 6 }} />Probe Verify Engine
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'lmsl-memory' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('lmsl-memory')}
            >
              <i className="fas fa-brain" style={{ marginRight: 6 }} />LMSL Memory
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'nvr-cascade' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('nvr-cascade')}
            >
              <i className="fas fa-route" style={{ marginRight: 6 }} />NVR &amp; Cascade Detect
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'prefetch-pipeline' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('prefetch-pipeline')}
            >
              <i className="fas fa-bolt" style={{ marginRight: 6 }} />Prefetch Pipeline
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'v6-v7-concepts' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('v6-v7-concepts')}
            >
              <i className="fas fa-layer-group" style={{ marginRight: 6 }} />V6/V7 Concepts
            </button>
          </div>
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 0: Executor Architecture — Form / Table / Page
       *  The CURRENT architecture: 1 unified entry + 3 context executors
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'executor-architecture' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-cubes" /> Current Architecture
              </div>
              <h1>Executor Architecture<br />Form / Table / Page</h1>
              <p className={styles.heroDesc}>
                The MCP tool layer dispatches StructuredIntent to one of three executors based on
                <code> intent.target.semantic_locator.context</code>. Each executor owns a UI region
                and exposes a CLI-like verb set. This replaces the legacy 39-tool approach.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-06-20</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> 1 PO · 2 BA · Architecture Team</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-code-branch" /> Replaces 39-tool approach</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Architecture Overview ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architecture: From 39 Tools to 1 + 3</div>
                  <div className={styles.sectionSubtitle}>
                    LLM shifts from "picking tools" to "filling parameters" — StructuredIntent dispatch
                  </div>
                </div>
              </div>

              {/* Architecture Diagram */}
              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────────┐
│  C# OrchestratorStepExecutor                                    │
│  └─ LLM Agent → StructuredIntent JSON                          │
│     └─ intent.target.semantic_locator.context = ?              │
└────────────┬────────────────────────────────────────────────────┘
             │
     ┌───────┼───────┐
     ▼       ▼       ▼
 ┌──────┐ ┌──────┐ ┌──────┐
 │ FORM │ │TABLE │ │ PAGE │   ← 3 Context Executors
 └──┬───┘ └──┬───┘ └──┬───┘
    │        │        │
    ▼        ▼        ▼
 fill      click    click       ← CLI-like verbs
 select    verify   navigate
 submit    input    verify
 verify    ellipsis wait
 clear     dropdown fill
 click              hover-trigger

┌─────────────────────────────────────────────────────────────────┐
│  Legacy: 39 individual tools (DEPRECATED)                      │
│  fill_input · select_option · click_button · verify_text · ... │
│  → Replaced by StructuredIntent + 3 executors                   │
└─────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key Insight: Operation Context, Not Page Navigation</div>
                  The executor boundary is <strong>operation context</strong>, not page navigation.
                  When Step 4 clicks a zh-CN link and navigates to a new page, the next step's executor
                  is determined by the <strong>new step's context</strong>, not by which page we're on.
                  Step 6's icon click uses PageExecutor because the icon is a page-level element,
                  even though we arrived via a table link click.
                </div>
              </div>
            </div>

            {/* ─── Section 2: Executor Comparison ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-table" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Executor Trio: Form / Table / Page</div>
                  <div className={styles.sectionSubtitle}>7-dimension comparison</div>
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
                      <td><code>form_executor.py</code></td>
                      <td><code>table_executor.py</code></td>
                      <td><code>page_executor.py</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 3: Dispatch Decision Flow ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-route" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Dispatch Decision Flow</div>
                  <div className={styles.sectionSubtitle}>From LLM to executor in 5 steps</div>
                </div>
              </div>

              <div className={styles.card}>
                <ol style={{ fontSize: 13, color: '#333', lineHeight: 2.0, paddingLeft: 20 }}>
                  <li>LLM receives step description → generates <code>StructuredIntent</code> JSON</li>
                  <li><code>intent.target.semantic_locator.context</code> determines the executor:
                    <ul style={{ marginTop: 4 }}>
                      <li><code>context: "form"</code> → <strong>FormExecutor</strong> — e.g. "fill 'Project Name' input with 'ProjectDT'"</li>
                      <li><code>context: "table"</code> → <strong>TableExecutor</strong> — e.g. "click link in first row, 'Project Name' column"</li>
                      <li><code>context: "page"</code> → <strong>PageExecutor</strong> — e.g. "click 'Document Translation' menu item" or "click 'Label Display Switch' icon"</li>
                    </ul>
                  </li>
                  <li>Executor receives <code>intent_json</code> + Playwright <code>page</code> object</li>
                  <li>Executor parses <code>action</code> (click/fill/select/verify) and dispatches to internal handler</li>
                  <li>Result: <code>{"{status: passed}"}</code> or <code>{"{status: warning, nav_transition: {...}}"}</code> or <code>{"{status: failed, error: ...}"}</code></li>
                </ol>
              </div>
            </div>

            {/* ─── Section 4: Real Example Mapping ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-flask" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Real Example — Document Translation Test Case</div>
                  <div className={styles.sectionSubtitle}>How each step maps to an executor</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Step</th>
                      <th>Action Description</th>
                      <th>context</th>
                      <th>Executor</th>
                      <th>Why?</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td>Click 'Document Translation' menu</td>
                      <td><code>page</code></td>
                      <td><strong>PageExecutor</strong></td>
                      <td>Menu item is page-level navigation</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td>Fill search box with 'ProjectDT'</td>
                      <td><code>form</code></td>
                      <td><strong>FormExecutor</strong></td>
                      <td>Input field with label/placeholder</td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td>Click 'Project Name' link in first row</td>
                      <td><code>table</code></td>
                      <td><strong>TableExecutor</strong></td>
                      <td>Link inside a table cell</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td>Click 'zh-CN' language link</td>
                      <td><code>table</code></td>
                      <td><strong>TableExecutor</strong></td>
                      <td>Language link in sub-table row</td>
                    </tr>
                    <tr>
                      <td>6</td>
                      <td>Click 'Label Display Switch' icon</td>
                      <td><code>page</code></td>
                      <td><strong>PageExecutor</strong></td>
                      <td>Icon is page-level (hover-triggered)</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 5: NVR (Navigation Verification Rule) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>NVR — Navigation Verification Rule</div>
                  <div className={styles.sectionSubtitle}>Cross-cutting concern: every click that expects navigation must verify URL change</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                  <strong>NVR</strong> lives in <code>_click_with_spa_wait</code>, not in project handlers.
                  Every project benefits automatically. The rule:
                </p>
                <ol style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                  <li>Record <code>url_before</code> and <code>dom_before</code> (body.innerHTML.length)</li>
                  <li>Click element (standard → force → JS dispatch)</li>
                  <li>Wait for URL change (<code>page.wait_for_url</code>, 6000ms timeout)</li>
                  <li>If URL unchanged: check DOM content change (SPA pushState/replaceState)</li>
                  <li>If still unchanged: check element visibility (may have been replaced)</li>
                  <li>Return <code>{"{status: warning, nav_transition: {changed: false}}"}</code> if no change detected</li>
                </ol>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Anti-Double-Click Protection</div>
                  After the first click attempt, NVR checks if URL already changed before retrying.
                  This prevents the "two zh-CN pages" bug where strict mode throws but the click actually succeeded.
                </div>
              </div>
            </div>

            {/* ─── Section 6: Waiting Strategy (Migrated from Documentation) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-hourglass-half" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>MCP Tool Waiting Strategy</div>
                  <div className={styles.sectionSubtitle}>Fast-Path + Fallback: 92% worst-case wait reduction</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                  All MCP tools follow a <strong>Fast-Path + Fallback</strong> pattern: Playwright native wait
                  as the fast path (returns as soon as the element is ready), with short <code>asyncio.sleep()</code>
                  as fallback for edge cases (CSS animation mid-state, iframe focus switch, SPA routing).
                </p>
                <div style={{ fontFamily: 'monospace', fontSize: 12, background: '#f6f8fa', padding: 12, borderRadius: 6, marginTop: 8 }}>
                  Playwright Native Wait (fast path, ~100-500ms) → Timeout? → asyncio.sleep() (fallback, 0.5-1s) → Proceed
                </div>
              </div>

              <Collapsible title="Why Playwright Native Wait Has Blind Spots" defaultOpen={false}>
                <div className={styles.card}>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                    Playwright's built-in waits are powerful, but they have blind spots when combined with
                    <strong> Element Plus</strong> (Vue UI framework) and <strong>SPA routing</strong>:
                  </p>
                  <ul style={{ fontSize: 13, color: '#555', lineHeight: 1.8, paddingLeft: 20 }}>
                    <li><strong>Element Plus animation trap:</strong> CSS transition makes elements "visible" before truly interactable</li>
                    <li><strong>SPA route detection:</strong> <code>wait_for_function()</code> replaces <code>wait_for_load_state()</code> for pushState/replaceState</li>
                    <li><strong>Loading mask:</strong> <code>wait_for(state="hidden")</code> fully replaces 30s manual polling</li>
                    <li><strong>Scenario-specific tuning:</strong> each sleep duration matches animation duration + margin</li>
                  </ul>
                  <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                    <i className={`fas fa-chart-line ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>92% Worst-Case Wait Reduction</div>
                      From ~80s to ~6.5s across all tools. Normal cases are 3-10x faster.
                    </div>
                  </div>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 7: Self-Healing & Script Portability (Migrated from Documentation) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-shield-heart" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Self-Healing Engine & Script Portability</div>
                  <div className={styles.sectionSubtitle}>Two-pillar architecture: portability × self-healing</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                  A two-pillar architecture that separates script generation (portability) from execution
                  resilience (self-healing).
                </p>
                <div style={{ display: 'flex', gap: 12, marginTop: 12 }}>
                  <div style={{ flex: 1, padding: 12, background: '#f0f7ff', borderRadius: 8, border: '1px solid #91d5ff' }}>
                    <h4 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#1890ff' }}>
                      <i className="fas fa-shield-heart" style={{ marginRight: 6 }} />Pillar 1: Engine-Layer Self-Healing
                    </h4>
                    <ul style={{ fontSize: 12, color: '#333', lineHeight: 1.8, paddingLeft: 16, margin: 0 }}>
                      <li>4 strategies: detect_async_navigation, wait_for_navigation, retry_with_force_click, retry_with_extended_timeout</li>
                      <li>Diagnosis-driven strategy selection via real-time page.evaluate (&lt;50ms)</li>
                      <li>Zero-script-intrusion: sample_code is pure native Playwright</li>
                    </ul>
                  </div>
                  <div style={{ flex: 1, padding: 12, background: '#f6ffed', borderRadius: 8, border: '1px solid #b7eb8f' }}>
                    <h4 style={{ margin: '0 0 8px 0', fontSize: 13, color: '#52c41a' }}>
                      <i className="fas fa-suitcase" style={{ marginRight: 6 }} />Pillar 2: Script Portability
                    </h4>
                    <ul style={{ fontSize: 12, color: '#333', lineHeight: 1.8, paddingLeft: 16, margin: 0 }}>
                      <li>Pure native Playwright — no injected functions</li>
                      <li>Lock scripts frozen and replayed in any environment</li>
                      <li>AST whitelist validation rejects non-portable patterns</li>
                      <li>Service Team / Customer boundary: LLM contained in authoring phase</li>
                    </ul>
                  </div>
                </div>
              </div>

              <Collapsible title="Self-Healing Strategy Details" defaultOpen={false}>
                <div className={styles.card}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Strategy</th>
                        <th>When</th>
                        <th>How</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>detect_async_navigation</code></td>
                        <td>Click succeeded but page didn't navigate immediately</td>
                        <td>Poll URL for 2s, return success if changed</td>
                      </tr>
                      <tr>
                        <td><code>wait_for_navigation</code></td>
                        <td>Element is a link but SPA routing is slow</td>
                        <td><code>page.wait_for_url()</code> with 6s timeout</td>
                      </tr>
                      <tr>
                        <td><code>retry_with_force_click</code></td>
                        <td>Element is covered by overlay or animation</td>
                        <td><code>el.click(force=True)</code> bypasses visibility check</td>
                      </tr>
                      <tr>
                        <td><code>retry_with_extended_timeout</code></td>
                        <td>Element not found within default timeout</td>
                        <td>Retry with 2x timeout</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </Collapsible>

              <Collapsible title="Lock Safety Guarantee" defaultOpen={false}>
                <div className={styles.card}>
                  <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                    <li><code>AutoLockPassedStepsAsync</code> only locks steps with <code>status="passed"</code></li>
                    <li><code>WriteLockRecordAsync</code> freezes the script snapshot</li>
                    <li><code>LockVariableReplacementService</code> does string-only <code>{"{UserVarName}"}</code> replacement on frozen scripts</li>
                    <li><strong>Graceful Fallback:</strong> LLM-direct validation failure transparently falls back to sample_code path</li>
                  </ul>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 8: audit_dom Dual Mode ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-search" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>audit_dom Dual Mode</div>
                  <div className={styles.sectionSubtitle}>Lightweight diagnosis vs full forensics</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Mode</th>
                      <th>Size</th>
                      <th>When</th>
                      <th>Content</th>
                    </tr>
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
                  No project-specific instrumentation needed.
                </div>
              </div>
            </div>

            {/* ─── Cross-link to Context Capture page (P0-A) ─── */}
            <div className={styles.card} style={{ borderColor: '#1890ff', background: '#e6f7ff' }}>
              <div className={styles.cardBody} style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
                <i className="fas fa-project-diagram" style={{ fontSize: 32, color: '#1890ff' }} />
                <div style={{ flex: 1 }}>
                  <div className={styles.cardTitle} style={{ color: '#0050b3' }}>
                    New: Context Capture &amp; Intent Hint (P0-A)
                  </div>
                  <p style={{ margin: '4px 0 0', color: '#595959' }}>
                    The standardization phase now emits structured <code>intent_hint</code> and the
                    orchestrator holds a <code>CaseExecutionContext</code> per run. See the dedicated
                    page for the 9-stage pipeline, router decision tree, and verification checklist.
                  </p>
                </div>
                <a
                  href="/context-capture"
                  style={{
                    padding: '8px 16px',
                    background: '#1890ff',
                    color: '#fff',
                    borderRadius: 6,
                    textDecoration: 'none',
                    whiteSpace: 'nowrap',
                  }}
                >
                  Open Context Capture <i className="fas fa-arrow-right" style={{ marginLeft: 4 }} />
                </a>
              </div>
            </div>

            <div className={styles.guideFooter}>
              Executor Architecture Guide &middot; Reviewed by 1 PO, 2 BAs, Architecture Team &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 1: MCP Tool Self-Healing & Semantic Definition Guide
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'mcp-tools' && (
        <>
          {/* ─── Current MCP Tool Landscape (2-Layer Architecture) ─── */}
          <div style={{ background: 'linear-gradient(135deg, #f0f5ff 0%, #e6f7ff 100%)', padding: '32px 24px', borderBottom: '1px solid #d6e4ff' }}>
            <div style={{ maxWidth: 1200, margin: '0 auto' }}>
              <div style={{ textAlign: 'center', marginBottom: 24 }}>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, background: '#1890ff', color: 'white', padding: '4px 14px', borderRadius: 20, fontSize: 12, fontWeight: 600, marginBottom: 12 }}>
                  <i className="fas fa-layer-group" /> Current Architecture
                </div>
                <h1 style={{ fontSize: 28, color: '#1a1a2e', margin: '0 0 8px', fontWeight: 700 }}>MCP Tool Landscape</h1>
                <p style={{ color: '#555', fontSize: 14, maxWidth: 720, margin: '0 auto', lineHeight: 1.7 }}>
                  The MCP Server exposes tools in <strong>2 layers</strong>: an infrastructure layer for browser/session
                  control, and a unified NL dispatch entry that routes LLM-parsed intents to project-specific executors.
                  Project-specific fixed tools (Layer 3) have been <strong>deprecated</strong> in favor of the
                  StructuredIntent + executor pattern.
                </p>
              </div>

              {/* Layer 1: Infrastructure */}
              <div style={{ background: 'white', borderRadius: 10, padding: 20, marginBottom: 16, boxShadow: '0 2px 8px rgba(0,0,0,0.06)', borderLeft: '4px solid #1890ff' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                  <div style={{ width: 36, height: 36, borderRadius: 8, background: '#e6f7ff', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#1890ff' }}>
                    <i className="fas fa-server" />
                  </div>
                  <div>
                    <div style={{ fontSize: 16, fontWeight: 700, color: '#1a1a2e' }}>Layer 1 — Infrastructure <code style={{ background: '#f0f0f0', padding: '2px 8px', borderRadius: 4, fontSize: 12, color: '#d4380d' }}>playwright_mcp</code></div>
                    <div style={{ fontSize: 12, color: '#888' }}>Global shared tools for browser lifecycle, session management &amp; diagnostics</div>
                  </div>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 8 }}>
                  {[
                    { name: 'execute_script', desc: 'Core script execution entry' },
                    { name: 'login', desc: 'Login router → project strategy' },
                    { name: 'close_browser', desc: 'Close browser (2min delay for debug)' },
                    { name: 'close_page_by_id', desc: 'Close active page' },
                    { name: 'open_homepage', desc: 'Open homepage' },
                    { name: 'audit_dom', desc: 'DOM audit (failure diagnosis)' },
                    { name: 'collect_heal_signal', desc: 'Heal signal (pre-step routing)' },
                    { name: 'capture_page', desc: 'Screenshot + DOM capture' },
                    { name: 'get_page_html', desc: 'Get current page HTML' },
                    { name: 'check_login_state', desc: 'Check login state' },
                    { name: 'data_cleaning', desc: 'Data cleaning' },
                    { name: 'ping', desc: 'Heartbeat check' },
                    { name: 'session_status', desc: 'SessionPool status (debug)' },
                    { name: 'semantic_cache_stats', desc: 'Semantic cache stats (debug)' },
                    { name: 'simulate_browser_crash', desc: 'Simulate crash (test)' },
                  ].map(t => (
                    <div key={t.name} style={{ padding: '8px 10px', background: '#fafafa', borderRadius: 6, border: '1px solid #f0f0f0' }}>
                      <div style={{ fontFamily: 'monospace', fontSize: 12, color: '#1890ff', fontWeight: 600 }}>{t.name}</div>
                      <div style={{ fontSize: 11, color: '#888', marginTop: 2 }}>{t.desc}</div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Layer 2: NL Dispatch */}
              <div style={{ background: 'white', borderRadius: 10, padding: 20, marginBottom: 16, boxShadow: '0 2px 8px rgba(0,0,0,0.06)', borderLeft: '4px solid #722ed1' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                  <div style={{ width: 36, height: 36, borderRadius: 8, background: '#f9f0ff', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#722ed1' }}>
                    <i className="fas fa-route" />
                  </div>
                  <div>
                    <div style={{ fontSize: 16, fontWeight: 700, color: '#1a1a2e' }}>Layer 2 — NL Dispatch <code style={{ background: '#f0f0f0', padding: '2px 8px', borderRadius: 4, fontSize: 12, color: '#d4380d' }}>register_nl_tools</code></div>
                    <div style={{ fontSize: 12, color: '#888' }}>Single unified entry — LLM-parsed StructuredIntent → project executor</div>
                  </div>
                </div>
                <div style={{ padding: '12px 14px', background: '#fafafa', borderRadius: 6, border: '1px solid #f0f0f0' }}>
                  <div style={{ fontFamily: 'monospace', fontSize: 13, color: '#722ed1', fontWeight: 600 }}>structured_intent_executor</div>
                  <div style={{ fontSize: 12, color: '#666', marginTop: 4, lineHeight: 1.6 }}>
                    Receives a <strong>StructuredIntent</strong> JSON from the LLM, inspects
                    <code style={{ background: '#f0f0f0', padding: '1px 6px', borderRadius: 3, fontSize: 11 }}>target.semantic_locator.context</code>
                    and dispatches to the matching project executor:
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                    {['context=table → table_executor', 'context=form → form_executor', 'context=page/menu → page_executor', 'context=modal → modal_executor'].map(x => (
                      <span key={x} style={{ fontSize: 11, background: '#f9f0ff', color: '#722ed1', padding: '3px 10px', borderRadius: 12, fontFamily: 'monospace' }}>{x}</span>
                    ))}
                  </div>
                  <div style={{ fontSize: 11, color: '#999', marginTop: 8, fontStyle: 'italic' }}>
                    Note: Each call generates a full template script (e.g. Flow page_executor ≈ 1900 lines / 140KB).
                  </div>
                </div>
              </div>

              {/* Deprecated Layer 3 */}
              <div style={{ background: '#fffbe6', borderRadius: 10, padding: 16, border: '1px dashed #ffe58f' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                  <i className="fas fa-ban" style={{ color: '#d48806' }} />
                  <strong style={{ color: '#d48806', fontSize: 13 }}>Layer 3 — Project-specific fixed tools (DEPRECATED)</strong>
                </div>
                <div style={{ fontSize: 12, color: '#8c8c8c', lineHeight: 1.6 }}>
                  Legacy per-project tools (e.g. <code>fill_input_with_length</code>, <code>click_button_after_title</code>) have been
                  superseded by the <strong>StructuredIntent + executor</strong> pattern. They remain only for backward compatibility
                  with locked scripts (Run standard mode). New test cases should use <code>structured_intent_executor</code>.
                </div>
              </div>
            </div>
          </div>

          {/* Deprecation Banner */}
          <div style={{ background: '#fffbe6', borderBottom: '2px solid #ffe58f', padding: '12px 24px', display: 'flex', alignItems: 'center', gap: 12 }}>
            <i className="fas fa-exclamation-triangle" style={{ color: '#d48806', fontSize: 18 }} />
            <div style={{ flex: 1 }}>
              <strong style={{ color: '#d48806' }}>Legacy Documentation:</strong>
              <span style={{ color: '#666', marginLeft: 8 }}>
                This guide describes the <strong>legacy 39-tool approach</strong>. The current architecture uses
                <strong> StructuredIntent + 3 context executors</strong> (Form/Table/Page).
                See the <strong>Executor Architecture</strong> tab for the current design.
              </span>
            </div>
            <button
              onClick={() => setActiveTab('executor-architecture')}
              style={{ background: '#1890ff', color: 'white', border: 'none', padding: '6px 16px', borderRadius: 4, cursor: 'pointer', fontSize: 12 }}
            >
              Go to Executor Architecture →
            </button>
          </div>

          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-rocket" /> Paradigm Shift
              </div>
              <h1>MCP Tool Self-Healing &<br />Semantic Definition Guide</h1>
              <p className={styles.heroDesc}>
                How semantic tool definitions enable AI self-healing — and why writing scripts
                instead of semantic tools is the #1 mistake that kills test reliability at scale.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: The Paradigm Shift ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-lightbulb" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Paradigm Shift: Script vs. Semantic</div>
                  <div className={styles.sectionSubtitle}>Why your test automation keeps breaking</div>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-times-circle" /> OLD: Script Mindset
                  </div>
                  <div style={{ fontSize: 13, color: '#555', lineHeight: 1.7 }}>
                    <p><strong>You write:</strong> "Click the 3rd button inside the 2nd div of the form"</p>
                    <p><strong>What happens:</strong> UI changes → selector breaks → test fails → you fix it manually</p>
                    <p><strong>Result:</strong> Constant maintenance, flaky tests, zero self-healing</p>
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-check-circle" /> NEW: Semantic Mindset
                  </div>
                  <div style={{ fontSize: 13, color: '#555', lineHeight: 1.7 }}>
                    <p><strong>You write:</strong> "Fill 'John' into the 'First Name' textbox"</p>
                    <p><strong>What happens:</strong> AI resolves label→input, handles DOM changes, validates result</p>
                    <p><strong>Result:</strong> Self-healing, resilient tests, minimal maintenance</p>
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-brain ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key Insight</div>
                  In the script mindset, <em>you</em> tell the computer <strong>how</strong> to do something (which element, which selector).
                  In the semantic mindset, you tell the AI <strong>what</strong> you want (fill this label with this value),
                  and the AI figures out <strong>how</strong>. This is the foundation of self-healing.
                </div>
              </div>
            </div>

            {/* ─── Section 2: What Makes a Tool "Semantic" ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-puzzle-piece" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>What Makes a Tool "Semantic"</div>
                  <div className={styles.sectionSubtitle}>The 5 pillars of self-healing tool design</div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                {[
                  {
                    no: '1', color: '#0066ff',
                    title: 'Intent Over Implementation',
                    desc: 'Tool parameters describe WHAT (label, value), not HOW (selector, xpath). The AI resolves the DOM path at runtime.'
                  },
                  {
                    no: '2', color: '#00a63e',
                    title: 'Multi-Strategy Resolution',
                    desc: 'Try label[for] → aria-labelledby → placeholder → get_by_text → div:has-text. If one fails, the next takes over.'
                  },
                  {
                    no: '3', color: '#6b21b0',
                    title: 'Post-Action Validation',
                    desc: 'After filling, check for frontend validation errors (Element Plus / Ant Design). Return structured error, not just "passed".'
                  },
                  {
                    no: '4', color: '#d48806',
                    title: 'Structured Error Reporting',
                    desc: 'Return {"status": "failed", "error": "specific message"} not a raw exception. The error message should be human-readable and AI-parseable.'
                  },
                  {
                    no: '5', color: '#f5222d',
                    title: 'Context-Aware Fallback',
                    desc: 'When the primary strategy fails, use semantic fallback (form-item ancestor search) instead of brittle DOM-level hacks.'
                  },
                ].map(p => (
                  <div key={p.no} className={styles.principleCard}>
                    <div className={styles.principleNumber} style={{ background: `${p.color}15`, color: p.color }}>{p.no}</div>
                    <div className={styles.principleTitle}>{p.title}</div>
                    <div className={styles.principleDesc}>{p.desc}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* ─── Section 3: Resolution Chain Deep Dive ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Resolution Chain: How Semantic Tools Find Elements</div>
                  <div className={styles.sectionSubtitle}>The 5-level fallback that makes self-healing possible</div>
                </div>
              </div>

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
                    Find visible text, walk up to el-form-item, find input inside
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

              <Collapsible title="Real-World Example: fill_input_by_label_or_placeholder Resolution Chain" defaultOpen={false}>
                <div className={styles.codeBlock}>
{`# The AI receives: "Enter 'HQ Job' into the 'Job Post Title' textbox"
# The semantic tool resolves it through 5 levels:

# Level 1: label[for] — Direct & fastest
label = page.locator("label:has-text('Job Post Title')")
for_attr = await label.get_attribute("for")  # e.g., "jobTitle"
input = page.locator(f"#{for_attr}")         # Direct hit!

# Level 2: aria-labelledby — Accessibility standard
input = page.locator("input[aria-labelledby]")
labelledby = await input.get_attribute("aria-labelledby")
label = page.locator(f"#{labelledby}")
# Check if label text matches "Job Post Title"

# Level 3: placeholder — Common in search boxes
input = page.get_by_placeholder("Job Post Title")

# Level 4: get_by_text → form-item ancestor — Semantic DOM walk
text = page.get_by_text("Job Post Title", exact=True)
form_item = text.locator("xpath=ancestor::*[contains(@class,'el-form-item')][1]")
input = form_item.locator("input").first

# Level 5: div:has-text — Last resort
div = page.locator("div:has-text('Job Post Title')")
# ... walk up to find input`}
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 4: Anti-Patterns ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-ban" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Anti-Patterns: What Kills Self-Healing</div>
                  <div className={styles.sectionSubtitle}>Mistakes we've seen in production and how to fix them</div>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-thumbs-down" /> Anti-Pattern: Brittle DOM Chains
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`# NEVER do this — breaks on any UI change
page.get_by_text("Submit").last\\
  .locator("..")\\
  .locator("input")\\
  .first`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Why it fails: Relies on DOM sibling order. Adding one element breaks everything.
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-thumbs-up" /> Correct: Semantic Ancestor Walk
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`# DO this — resilient to DOM changes
text_el = page.get_by_text("Submit", exact=True)
form_item = text_el.locator(
  "xpath=ancestor::*[contains(@class,'el-form-item')][1]"
)
input = form_item.locator("input").first`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Why it works: Walks up to semantic container, finds input within. DOM reordering is harmless.
                  </div>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-thumbs-down" /> Anti-Pattern: Hardcoded Selectors
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`# NEVER do this — tied to specific CSS classes
page.locator(
  "#app > div > div:nth-child(3) > form > div:nth-child(2) input"
)`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Why it fails: Any CSS refactor, any component restructure breaks it.
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-thumbs-up" /> Correct: Label-Based Resolution
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`# DO this — label text is stable across refactors
label = page.locator("label:has-text('Email')")
for_attr = await label.get_attribute("for")
input = page.locator(f"#{for_attr}")`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Why it works: Labels are business-level, not implementation-level.
                  </div>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-thumbs-down" /> Anti-Pattern: Unreachable Code
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`# NEVER do this — locator code after return statement
async def __exec__():
    return json.dumps({"status": "passed"})
    # This code is UNREACHABLE!
    dropdown = page.locator("div.el-select")`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Why it fails: Code after return never executes. Step appears to pass but does nothing.
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-thumbs-up" /> Correct: All Logic in __exec__ Body
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`# DO this — all logic before return
async def __exec__():
    try:
        dropdown = page.locator("div.el-select")
        await dropdown.click()
        # ... all interaction code here ...
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Why it works: Every line executes. Errors are caught and reported.
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 5: Tool Definition Checklist ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-clipboard-check" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Tool Definition Checklist</div>
                  <div className={styles.sectionSubtitle}>Before you submit a new MCP tool, verify every item</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.checklist}>
                  {[
                    { pass: true, text: 'Parameters use semantic identifiers (label, placeholder) not CSS selectors or xpaths' },
                    { pass: true, text: 'Docstring includes Natural Language Examples showing how AI should describe the action' },
                    { pass: true, text: 'Resolution chain has at least 3 fallback strategies (label → aria → placeholder → text)' },
                    { pass: true, text: 'Post-action validation is included (frontend validation check, visibility check, etc.)' },
                    { pass: true, text: 'Error returns structured JSON: {"status": "failed", "error": "specific message"}' },
                    { pass: true, text: 'Error message is human-readable and includes the identifier that failed (e.g., "Cannot locate input for \'First Name\'")' },
                    { pass: true, text: 'No unreachable code after return statements' },
                    { pass: true, text: 'No hardcoded DOM positions (nth-child, .last, index-based)' },
                    { pass: true, text: 'Timeout values use constants (FAST_TIMEOUT, LOAD_TIMEOUT) not magic numbers' },
                    { pass: true, text: 'iframe handling is included if the tool might encounter rich text editors' },
                    { pass: false, text: 'Tool name describes HOW (click_third_button) instead of WHAT (click_button_or_text)' },
                    { pass: false, text: 'Tool returns raw exception string instead of structured JSON' },
                    { pass: false, text: 'Tool uses fragile get_by_text().last.locator("..").locator("input") chains' },
                  ].map((item, i) => (
                    <div key={i} className={styles.checkItem}>
                      <i className={`fas ${item.pass ? 'fa-check-circle' : 'fa-times-circle'} ${styles.checkIcon} ${item.pass ? styles.checkPass : styles.checkFail}`} />
                      <span>{item.text}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* ─── Section 6: Tool Categories ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-layer-group" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Tool Categories & Naming Conventions</div>
                  <div className={styles.sectionSubtitle}>How we organize 19+ tools for maximum AI comprehension</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th>Prefix</th>
                      <th>Behavior</th>
                      <th>Return on Failure</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>Action</span></td>
                      <td><code>fill_, select_, click_, navigate_, close_, upload_, check_, keyboard_</code></td>
                      <td>Perform operation, no assertion</td>
                      <td>{"{status: failed, error: msg}"}</td>
                    </tr>
                    <tr>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Verification</span></td>
                      <td><code>verify_</code></td>
                      <td>Assert expected state</td>
                      <td>{"{status: failed, error: msg, expected: x, actual: y}"}</td>
                    </tr>
                    <tr>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>Navigation</span></td>
                      <td><code>navigate_, table_navigation_</code></td>
                      <td>Move between pages/menus</td>
                      <td>{"{status: failed, error: msg}"}</td>
                    </tr>
                    <tr>
                      <td><span className={`${styles.tag} ${styles.tagPurple}`}>Table</span></td>
                      <td><code>table_</code></td>
                      <td>Interact with table elements</td>
                      <td>{"{status: failed, error: msg}"}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Critical: Verification Tools Must Return Expected vs. Actual</div>
                  When a <code>verify_</code> tool fails, it MUST include both <code>expected</code> and <code>actual</code> values.
                  Without this, the AI cannot determine <em>why</em> the verification failed — only that it did.
                  This is the difference between "something went wrong" and "the dropdown showed 'Active' instead of 'Inactive'".
                </div>
              </div>
            </div>

            {/* ─── Section 6.5: Architecture & Layered Design ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architecture: Four-Layer Design</div>
                  <div className={styles.sectionSubtitle}>How 4 platforms share 19 common tools, with site-specific behavior handled by handler adapters</div>
                </div>
              </div>

              {/* Architecture Diagram */}
              <div className={styles.card}>
                <div style={{ textAlign: 'center', marginBottom: 16 }}>
                  <span className={`${styles.tag} ${styles.tagPurple}`}>Architecture Overview</span>
                </div>
                <div style={{ fontFamily: 'monospace', fontSize: 13, lineHeight: 1.8, background: '#1a1a2e', color: '#e0e0e0', padding: 24, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0, color: '#e0e0e0' }}>{`┌─────────────────────────────────────────────────────────────────┐
│                    Platform Entry Points                         │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────┐ ┌───────────┐  │
│  │ oneforma_     │ │ ups_         │ │ intune_  │ │ flow_     │  │
│  │ tools.py      │ │ tools.py     │ │ tools.py │ │ tools.py  │  │
│  └──────┬───────┘ └──────┬───────┘ └────┬─────┘ └─────┬─────┘  │
│         │                │              │             │          │
│         ▼                ▼              ▼             ▼          │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Layer 1: Common NL Tools  (nl_tools_registry.py)       │   │
│  │  register_nl_tools(mcp)  →  19 shared tools             │   │
│  │  fill_input · select_option · click_button · verify_*    │   │
│  │  navigate_menu · table_navigation · upload_file · ...    │   │
│  └──────────────────────────────────────────────────────────┘   │
│         │                │              │             │          │
│         ▼                ▼              ▼             ▼          │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────┐ ┌───────────┐  │
│  │ Layer 2:     │ │ Layer 2:     │ │ Layer 2: │ │ Layer 2:  │  │
│  │ oneforma_    │ │ ups_         │ │ intune_  │ │ flow_     │  │
│  │ business_    │ │ business_    │ │ business_│ │ business_ │  │
│  │ tools.py     │ │ tools.py     │ │ tools.py │ │ tools.py  │  │
│  │ (weather     │ │ (UPS-specific│ │ (Intune  │ │ (Flow     │  │
│  │  placeholder)│ │  workflows)  │ │  policies│ │  approvals│  │
│  └──────────────┘ └──────────────┘ └──────────┘ └───────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Layer 3: Site Adapters  (project_handlers/)             │   │
│  │  SiteAdapter base → oneforma_handler · ups_handler · ... │   │
│  │  Popup detection · language switching · pre/post hooks   │   │
│  │  (This is where dismiss_popup logic lives, NOT in MCP)   │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  Layer 4: Playwright Manager  (playwright_manager.py)    │   │
│  │  Browser lifecycle · script execution · auto-popup       │   │
│  │  Calls SiteAdapter hooks before/after each step          │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>

              {/* Four Layers Explained */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginTop: 16 }}>
                <div className={styles.card} style={{ borderTop: '3px solid #722ed1' }}>
                  <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8 }}>
                    <i className="fas fa-cubes" style={{ color: '#722ed1', marginRight: 6 }} />
                    Layer 1: Common NL Tools
                  </div>
                  <div style={{ fontSize: 13, color: '#666' }}>
                    <code>nl_tools_registry.py</code>
                  </div>
                  <div style={{ fontSize: 13, marginTop: 8, lineHeight: 1.6 }}>
                    19 semantic tools shared by <strong>all platforms</strong>.
                    One function call — <code>register_nl_tools(mcp)</code> — registers everything.
                    <br /><br />
                    <strong>Scope:</strong> fill, select, click, verify, navigate, table, upload, keyboard
                  </div>
                </div>
                <div className={styles.card} style={{ borderTop: '3px solid #1890ff' }}>
                  <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8 }}>
                    <i className="fas fa-puzzle-piece" style={{ color: '#1890ff', marginRight: 6 }} />
                    Layer 2: Business Logic Tools
                  </div>
                  <div style={{ fontSize: 13, color: '#666' }}>
                    <code>oneforma_business_tools.py</code> · <code>ups_business_tools.py</code> · etc.
                  </div>
                  <div style={{ fontSize: 13, marginTop: 8, lineHeight: 1.6 }}>
                    Domain-specific operations that combine multiple NL tools
                    into business workflows.
                    <br /><br />
                    <strong>Scope:</strong> OTP login, form submission, multi-step business flows
                  </div>
                </div>
                <div className={styles.card} style={{ borderTop: '3px solid #fa8c16' }}>
                  <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8 }}>
                    <i className="fas fa-shield-alt" style={{ color: '#fa8c16', marginRight: 6 }} />
                    Layer 3: Site Adapters (Handlers)
                  </div>
                  <div style={{ fontSize: 13, color: '#666' }}>
                    <code>project_handlers/oneforma_handler.py</code> · <code>ups_handler.py</code> · etc.
                  </div>
                  <div style={{ fontSize: 13, marginTop: 8, lineHeight: 1.6 }}>
                    Platform-specific browser behavior that <strong>cannot be expressed as MCP tools</strong>.
                    Called by Playwright Manager hooks, not by AI agents.
                    <br /><br />
                    <strong>Scope:</strong> popup detection/dismiss, language switching, noise patterns, pre/post step hooks
                  </div>
                </div>
                <div className={styles.card} style={{ borderTop: '3px solid #52c41a' }}>
                  <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8 }}>
                    <i className="fas fa-cogs" style={{ color: '#52c41a', marginRight: 6 }} />
                    Layer 4: Playwright Manager
                  </div>
                  <div style={{ fontSize: 13, color: '#666' }}>
                    <code>playwright_manager.py</code>
                  </div>
                  <div style={{ fontSize: 13, marginTop: 8, lineHeight: 1.6 }}>
                    The execution engine. Runs scripts, manages browser lifecycle,
                    and calls SiteAdapter hooks automatically.
                    <br /><br />
                    <strong>Scope:</strong> browser session, script execution, auto-popup dismissal, screenshot/video capture
                  </div>
                </div>
              </div>

              {/* Call Chain */}
              <div className={styles.card} style={{ marginTop: 16 }}>
                <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 12 }}>
                  <i className="fas fa-arrow-right" style={{ color: '#722ed1', marginRight: 6 }} />
                  Call Chain: How OneForma Registers Tools
                </div>
                <div style={{ fontFamily: 'monospace', fontSize: 13, lineHeight: 1.8, background: '#f6f8fa', padding: 16, borderRadius: 6 }}>
                  <div style={{ color: '#722ed1' }}>{'# oneforma_tools.py'}</div>
                  <div>{'from .nl_tools_registry import register_nl_tools'}</div>
                  <div>{'oneforma_mcp = FastMCP("oneforma")'}</div>
                  <div style={{ marginTop: 8, color: '#1890ff' }}>{'# Step 1: Register 19 common tools'}</div>
                  <div>{'register_nl_tools(oneforma_mcp)'}</div>
                  <div style={{ marginTop: 8, color: '#52c41a' }}>{'# Step 2: Register OneForma-specific tools'}</div>
                  <div>{'@oneforma_mcp.tool()'}</div>
                  <div>{'async def dismiss_popup(...): ...'}</div>
                  <div style={{ marginTop: 8, color: '#52c41a' }}>{'# Step 3: Business logic tools loaded separately'}</div>
                  <div>{'from .oneforma_business_tools import ...'}</div>
                </div>
              </div>

              {/* Design Principles */}
              <div className={styles.insightBox + ' ' + styles.insightBoxInfo} style={{ marginTop: 16 }}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why This Architecture Matters</div>
                  <div style={{ lineHeight: 1.8 }}>
                    <strong>1. DRY at scale</strong> — A bug fix in <code>nl_tools_registry.py</code> (like adding <code>expected</code>/<code>actual</code> fields)
                    instantly benefits all 4 platforms. No copy-paste, no drift.
                    <br />
                    <strong>2. Platform autonomy</strong> — Each platform can evolve its own tools without touching shared code.
                    OneForma's popup handling doesn't affect UPS workflows.
                    <br />
                    <strong>3. Testability</strong> — Common tools are tested once. Platform-specific tools are tested in isolation.
                    Business logic tools are tested end-to-end.
                    <br />
                    <strong>4. Onboarding</strong> — New platform? Create <code>xxx_tools.py</code>, call <code>register_nl_tools()</code>, add your specific tools. Done.
                  </div>
                </div>
              </div>

              {/* File Map */}
              <div className={styles.card} style={{ marginTop: 16 }}>
                <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 12 }}>
                  <i className="fas fa-folder-tree" style={{ color: '#722ed1', marginRight: 6 }} />
                  File Map
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>File</th><th>Layer</th><th>Platforms</th><th>Tool Count</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>nl_tools_registry.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagPurple}`}>L1 Common</span></td>
                      <td>All (OneForma, UPS, Intune, Flow)</td>
                      <td>19</td>
                    </tr>
                    <tr>
                      <td><code>oneforma_tools.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>L2 Entry</span></td>
                      <td>OneForma</td>
                      <td>0 (delegates to L1)</td>
                    </tr>
                    <tr>
                      <td><code>oneforma_business_tools.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>L2 Business</span></td>
                      <td>OneForma</td>
                      <td>—</td>
                    </tr>
                    <tr>
                      <td><code>oneforma_handler.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>L3 Adapter</span></td>
                      <td>OneForma</td>
                      <td>6 hooks</td>
                    </tr>
                    <tr>
                      <td><code>ups_tools.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>L2 Entry</span></td>
                      <td>UPS</td>
                      <td>0 (delegates to L1)</td>
                    </tr>
                    <tr>
                      <td><code>ups_handler.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>L3 Adapter</span></td>
                      <td>UPS</td>
                      <td>6 hooks</td>
                    </tr>
                    <tr>
                      <td><code>intune_tools.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>L2 Entry</span></td>
                      <td>Intune</td>
                      <td>0 (delegates to L1)</td>
                    </tr>
                    <tr>
                      <td><code>intune_handler.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>L3 Adapter</span></td>
                      <td>Intune</td>
                      <td>6 hooks</td>
                    </tr>
                    <tr>
                      <td><code>flow_tools.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>L2 Entry</span></td>
                      <td>Flow</td>
                      <td>0 (delegates to L1)</td>
                    </tr>
                    <tr>
                      <td><code>flow_handler.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>L3 Adapter</span></td>
                      <td>Flow</td>
                      <td>6 hooks</td>
                    </tr>
                    <tr>
                      <td><code>playwright_manager.py</code></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>L4 Engine</span></td>
                      <td>All</td>
                      <td>—</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 7: Self-Healing in Action ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-magic" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Self-Healing in Action: Real Scenarios</div>
                  <div className={styles.sectionSubtitle}>How semantic tools recover from changes that break scripts</div>
                </div>
              </div>

              <Collapsible title="Scenario 1: UI Refactor Moves Input Inside a Wrapper Div" defaultOpen={true}>
                <div className={styles.timeline}>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                    <div className={styles.timelineLabel}>Before Refactor</div>
                    <div className={styles.timelineContent}>
                      <code>{'<label for="email">Email</label><input id="email" />'}</code>
                      <br />Tool resolves via label[for] → #email → <span style={{ color: '#00a63e' }}>Success</span>
                    </div>
                  </div>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotError}`} />
                    <div className={styles.timelineLabel}>After Refactor</div>
                    <div className={styles.timelineContent}>
                      <code>{'<label for="email">Email</label><div class="wrapper"><input id="email" /></div>'}</code>
                      <br />Script approach: <span style={{ color: '#f5222d' }}>BROKEN</span> (sibling selector fails)
                      <br />Semantic tool: label[for] → #email → <span style={{ color: '#00a63e' }}>Still works!</span>
                    </div>
                  </div>
                </div>
              </Collapsible>

              <Collapsible title="Scenario 2: Label Text Changes Slightly" defaultOpen={false}>
                <div className={styles.timeline}>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                    <div className={styles.timelineLabel}>Before</div>
                    <div className={styles.timelineContent}>Label: "First Name" → Tool matches via label[for]</div>
                  </div>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotError}`} />
                    <div className={styles.timelineLabel}>After</div>
                    <div className={styles.timelineContent}>
                      Label: "Given Name" → label[for] fails, but placeholder="First Name" still works → <span style={{ color: '#00a63e' }}>Fallback succeeds</span>
                    </div>
                  </div>
                </div>
              </Collapsible>

              <Collapsible title="Scenario 3: Dropdown Options Change" defaultOpen={false}>
                <div className={styles.timeline}>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                    <div className={styles.timelineLabel}>Before</div>
                    <div className={styles.timelineContent}>
                      Select "DEO" from "Program Name" → Option exists → <span style={{ color: '#00a63e' }}>Success</span>
                    </div>
                  </div>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotError}`} />
                    <div className={styles.timelineLabel}>After</div>
                    <div className={styles.timelineContent}>
                      "DEO" renamed to "DEO-v2" → Tool returns: <code>{"{status: failed, error: \"'DEO' option not visible in Program Name dropdown\"}"}</code>
                      <br />AI reads the error, updates test to "DEO-v2" → <span style={{ color: '#00a63e' }}>Auto-fix</span>
                    </div>
                  </div>
                </div>
              </Collapsible>

              <Collapsible title="Scenario 4: Frontend Validation Catches Bad Input" defaultOpen={false}>
                <div className={styles.timeline}>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                    <div className={styles.timelineLabel}>Step</div>
                    <div className={styles.timelineContent}>Enter "HQ Job" into "Job Post Title"</div>
                  </div>
                  <div className={styles.timelineItem}>
                    <div className={`${styles.timelineDot} ${styles.timelineDotError}`} />
                    <div className={styles.timelineLabel}>Result</div>
                    <div className={styles.timelineContent}>
                      <code>{"{status: failed, error: \"Frontend validation failed for 'Job Post Title': Existing name, please enter a unique name.\"}"}</code>
                      <br />AI knows: the value is duplicate, not a locator issue → Suggests using a unique name with variable
                    </div>
                  </div>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 8: Writing Tool Docstrings ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-pen-fancy" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Writing Tool Docstrings for AI Comprehension</div>
                  <div className={styles.sectionSubtitle}>The docstring IS the API contract between your tool and the LLM</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-file-code" style={{ color: '#0066ff' }} /> Docstring Template
                </div>
                <div className={styles.codeBlock}>
{`@mcp.tool()
async def fill_input_by_label_or_placeholder(
    identifier: str,   # Semantic: label text or placeholder
    value: str = "placeholder"
) -> Dict[str, Any]:
    """Fill value into input field by label or placeholder.

    This method identifies the input field using either its label text
    or placeholder text. If multiple fields match, the first one will
    be used. After filling, it checks for frontend validation errors.

    Example of Natural Language Description:
        Enter 'test' in the 'First Name' text box
        Enter 'test' in the 'Survey Description' text box
        Fill 'identifier' in all 'value' text box

    Args:
        identifier: Text that matches either the label or placeholder
                   attribute of the target input field.
        value: The text value to fill into the input field.

    Returns:
        {"status": "passed"} or
        {"status": "failed", "error": "specific message"}
    """`}
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-star ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The "Natural Language Description" Section is Critical</div>
                  This is how the LLM learns to map user intent to your tool. Without it, the AI guesses which tool to use
                  and often picks the wrong one. <strong>Every tool MUST have at least 2-3 NL examples.</strong>
                </div>
              </div>
            </div>

            <div className={styles.guideFooter}>
              MCP Tool Self-Healing & Semantic Definition Guide &middot; Reviewed by 1 PM, 2 BAs, 3 Architects, 2 Test Experts &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 2: Error Context Is Information
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'error-context' && (
        <>
          {/* Hero */}
          <div className={styles.hero} style={{ background: 'linear-gradient(135deg, #1a0a28 0%, #2d1b44 50%, #1a0a28 100%)' }}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(107, 33, 176, 0.15)', borderColor: 'rgba(107, 33, 176, 0.3)', color: '#d3adf7' }}>
                <i className="fas fa-search-plus" /> Core Principle
              </div>
              <h1>Error Itself Is Not Information —<br />Error Context Is</h1>
              <p className={styles.heroDesc}>
                "Timeout 30000ms exceeded" tells you nothing. "Timeout on Step 14 selecting 'DEO' from
                'Program Name' dropdown, while Steps 1-5 passed" tells you everything.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Cross-reference to EvolveGuide for updated infrastructure basics */}
            <div style={{ background: '#e6f4ff', border: '1px solid #91caff', borderRadius: 8, padding: '10px 16px', marginBottom: 16, display: 'flex', alignItems: 'center', gap: 10 }}>
              <i className="fas fa-info-circle" style={{ color: '#1890ff', fontSize: 16 }} />
              <span style={{ fontSize: 13, color: '#555' }}>
                <strong>See also:</strong> The <a href="/evolve-guide" style={{ color: '#1890ff', textDecoration: 'underline' }}>Evolution Guide → Infrastructure</a> tab has the updated DebugInfo / ExecutionTrace / audit_dom schema basics.
              </span>
            </div>

            {/* ─── Section 1: The Problem ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-bug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Problem: Naked Errors Are Useless</div>
                  <div className={styles.sectionSubtitle}>Why most test failure reports waste your time</div>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-times-circle" /> Naked Error (Useless)
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`## Error
- Step 14 execution failed

## Quick Fix
- The operation timed out. Check if the page loaded.`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Questions you still have: Which element? What was it doing? Did previous steps work? What was the page state?
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-check-circle" /> Contextual Error (Actionable)
                  </div>
                  <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 12 }}>
{`## Error
- [Step 14] Select 'DEO' from 'Program Name' dropdown
  timed out after 30s

## Failed Step Details
Action: Select 'DEO' from 'Program Name' dropdown
Script Diagnosis: wait_for_load_state("networkidle")
  timed out — page still had pending requests

## Previous Steps (before failure)
- Step 1-5: All passed ✓

## Timeline
Step 13 (12:01:03) 8.2s ✓
Step 14 (12:01:11) 30.0s ✗ TIMEOUT`}
                  </div>
                  <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                    Now you know: The dropdown click worked but networkidle never completed. Likely an API call hanging.
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The Real Cost of Naked Errors</div>
                  When a test fails and the error message is just "execution failed", a human must:
                  (1) find the logs, (2) find the right timestamp, (3) correlate step numbers to actions,
                  (4) check previous steps, (5) examine the script, (6) guess the root cause.
                  <strong> This takes 15-45 minutes per failure. With contextual errors, it takes 30 seconds.</strong>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Context Dimensions ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-cubes" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The 6 Dimensions of Error Context</div>
                  <div className={styles.sectionSubtitle}>Every error report must answer these 6 questions</div>
                </div>
              </div>

              <div className={styles.principleGrid}>
                {[
                  {
                    no: '1', color: '#0066ff', title: 'What Failed',
                    desc: 'The specific action that failed, not just "Step N failed". Include the action verb, target element, and input value. Example: "Fill \'HQ Job\' into \'Job Post Title\' — Frontend validation: Existing name, please enter a unique name."'
                  },
                  {
                    no: '2', color: '#00a63e', title: 'Why It Failed',
                    desc: 'The causal chain, not just the symptom. "Step 7 failed because the value \'HQ Job\' already exists in the system. This is a data dependency issue, not a locator issue."'
                  },
                  {
                    no: '3', color: '#6b21b0', title: 'When It Failed',
                    desc: 'The execution timeline: when did the step start, how long did it run, what was the timeout? "Step 14 started at 12:01:11, ran for 30.0s, exceeded 30s timeout."'
                  },
                  {
                    no: '4', color: '#d48806', title: 'What Succeeded Before',
                    desc: 'Which steps passed before the first failure? This tells you the page state at failure time. "Steps 1-13 all passed. The form was partially filled when Step 14 timed out."'
                  },
                  {
                    no: '5', color: '#f5222d', title: 'What the Script Was Doing',
                    desc: 'The generated script diagnosis: which wait_for or assertion actually failed? "wait_for_load_state(networkidle) timed out — the page had pending API calls after clicking the dropdown."'
                  },
                  {
                    no: '6', color: '#13c2c2', title: 'Historical Pattern',
                    desc: 'Has this step failed before? Is it a recurring issue? "Step 7 has failed in 3 of the last 5 runs with the same error. This is a persistent data dependency issue."'
                  },
                ].map(p => (
                  <div key={p.no} className={styles.principleCard}>
                    <div className={styles.principleNumber} style={{ background: `${p.color}15`, color: p.color }}>{p.no}</div>
                    <div className={styles.principleTitle}>{p.title}</div>
                    <div className={styles.principleDesc}>{p.desc}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* ─── Section 3: Architecture ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-project-diagram" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architecture: How We Build Contextual Errors</div>
                  <div className={styles.sectionSubtitle}>From raw failure to actionable intelligence</div>
                </div>
              </div>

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

              <Collapsible title="DebugInfo: The Foundation of Error Context" defaultOpen={true}>
                <div className={styles.card} style={{ marginBottom: 0 }}>
                  <div className={styles.cardTitle}>
                    <i className="fas fa-database" style={{ color: '#0066ff' }} /> DebugInfo Entry Schema
                  </div>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Field</th>
                        <th>Purpose</th>
                        <th>Example</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>StepNo</code></td>
                        <td>Which step failed</td>
                        <td>7</td>
                      </tr>
                      <tr>
                        <td><code>Severity</code></td>
                        <td>Error level (Info/Warn/Error)</td>
                        <td>Error (2)</td>
                      </tr>
                      <tr>
                        <td><code>Category</code></td>
                        <td>What type of event</td>
                        <td>Execution</td>
                      </tr>
                      <tr>
                        <td><code>Message</code></td>
                        <td>Human-readable summary</td>
                        <td>Step 7 execution failed</td>
                      </tr>
                      <tr>
                        <td><code>ActualValue</code></td>
                        <td>The specific error (extracted from JSON)</td>
                        <td>Frontend validation failed for 'Job Post Title': Existing name...</td>
                      </tr>
                      <tr>
                        <td><code>Detail</code></td>
                        <td>Action + generated script</td>
                        <td>Action: Enter 'HQ Job'... Script: await page.fill(...)</td>
                      </tr>
                      <tr>
                        <td><code>ExpectedValue</code></td>
                        <td>What was expected</td>
                        <td>(empty for action steps)</td>
                      </tr>
                      <tr>
                        <td><code>Suggestion</code></td>
                        <td>Rule-based fix suggestion</td>
                        <td>Review the step action and check MCP tool output</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </Collapsible>

              <Collapsible title="Rule Engine: From Raw Data to Intelligence" defaultOpen={true}>
                <div className={styles.card} style={{ marginBottom: 0 }}>
                  <div className={styles.cardTitle}>
                    <i className="fas fa-cogs" style={{ color: '#6b21b0' }} /> Analysis Pipeline
                  </div>
                  <div className={styles.timeline}>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                      <div className={styles.timelineLabel}>Phase 1: Collect</div>
                      <div className={styles.timelineContent}>
                        Load DebugInfo entries for the failed RunGuid. Filter Error-severity entries. Count = N errors.
                      </div>
                    </div>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                      <div className={styles.timelineLabel}>Phase 2: WhatFailed</div>
                      <div className={styles.timelineContent}>
                        Aggregate step-level errors: <code>[Step 7] [Execution] Frontend validation failed for 'Job Post Title'...</code>
                      </div>
                    </div>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                      <div className={styles.timelineLabel}>Phase 3: WhyItFailed (Causal Chain)</div>
                      <div className={styles.timelineContent}>
                        Build causal chain: "I found the problem — Step 7 failed: Frontend validation failed..." + cascade analysis for downstream steps.
                      </div>
                    </div>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                      <div className={styles.timelineLabel}>Phase 4: Timeline</div>
                      <div className={styles.timelineContent}>
                        Load ExecutionTrace: Step start/end times, durations, status. Identify timeout patterns.
                      </div>
                    </div>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotActive}`} />
                      <div className={styles.timelineLabel}>Phase 5: Script Diagnosis</div>
                      <div className={styles.timelineContent}>
                        Parse the generated script to identify which specific wait_for or assertion caused the failure.
                      </div>
                    </div>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotSuccess}`} />
                      <div className={styles.timelineLabel}>Phase 6: Historical Pattern</div>
                      <div className={styles.timelineContent}>
                        Check if this step failed in previous runs. "Step 7 has failed 3/5 times with the same error."
                      </div>
                    </div>
                  </div>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 4: Real Examples ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-flask" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Real Examples: Before & After</div>
                  <div className={styles.sectionSubtitle}>From our production system — actual failure reports</div>
                </div>
              </div>

              <Collapsible title="Example 1: Frontend Validation Failure (Step 7)" defaultOpen={true}>
                <div className={styles.comparison}>
                  <div className={styles.comparisonBad}>
                    <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                      <i className="fas fa-times-circle" /> Before (No Context)
                    </div>
                    <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 11 }}>
{`Root Cause: Step 0 failed: test case execution failed

Execution:
Step 7 execution failed
Expected: - | Actual: {"status":"failed","error":"Frontend validation..."}

Fix:
- Step 0: Check individual step results
- Step 0: Browser session is ready`}
                    </div>
                  </div>
                  <div className={styles.comparisonGood}>
                    <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                      <i className="fas fa-check-circle" /> After (Full Context)
                    </div>
                    <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 11 }}>
{`Root Cause: I found the problem — Step 7 failed:
Frontend validation failed for 'Job Post Title':
Existing name, please enter a unique name.

Failed Step Details:
Action: Enter 'HQ Job' into the 'Job Post Title' textbox
Expected: (unique value)
Actual: Frontend validation: Existing name, please
  enter a unique name.
Script Diagnosis: get_frontend_validation_error()
  detected is-error state on el-form-item

Timeline:
Step 6 (12:00:58) 2.1s ✓ Login completed
Step 7 (12:01:00) 1.8s ✗ VALIDATION ERROR

Historical Pattern:
Step 7 has failed 3/5 recent runs with the same
validation error. This is a persistent data issue.

Quick Fix:
Use a unique value with a variable:
Enter 'HQ Job {timestamp}' instead of 'HQ Job'`}
                    </div>
                  </div>
                </div>
              </Collapsible>

              <Collapsible title="Example 2: Timeout Failure (Step 14)" defaultOpen={false}>
                <div className={styles.comparison}>
                  <div className={styles.comparisonBad}>
                    <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                      <i className="fas fa-times-circle" /> Before (No Context)
                    </div>
                    <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 11 }}>
{`Root Cause: Step 0 failed: execution failed

Execution:
Step 14 execution failed

Fix:
- The operation timed out. Check if the page loaded.`}
                    </div>
                  </div>
                  <div className={styles.comparisonGood}>
                    <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                      <i className="fas fa-check-circle" /> After (Full Context)
                    </div>
                    <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 11 }}>
{`Root Cause: I found the problem — Step 14 failed:
Timeout 30000ms exceeded.

Failed Step Details:
Action: Select 'DEO' from 'Program Name' dropdown
Generated Script:
  await page.wait_for_load_state("networkidle",
    timeout=30000)  ← THIS timed out
  await dropdown_wrapper.click()
  await options_panel.wait_for(state="visible")
  await deo_option.wait_for(state="visible")

Script Diagnosis: wait_for_load_state("networkidle")
timed out — page had pending network requests after
previous step. The dropdown may not have loaded.

Previous Steps (before first failure):
- Steps 1-13: All passed ✓

Timeline:
Step 13 (12:01:03) 8.2s ✓
Step 14 (12:01:11) 30.0s ✗ TIMEOUT

Quick Fix:
1. Add explicit wait for dropdown visibility before
   clicking
2. Replace networkidle with domcontentloaded
3. Increase timeout or add retry logic`}
                    </div>
                  </div>
                </div>
              </Collapsible>

              <Collapsible title="Example 3: Dropdown Option Not Found (Step 16)" defaultOpen={false}>
                <div className={styles.comparison}>
                  <div className={styles.comparisonBad}>
                    <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                      <i className="fas fa-times-circle" /> Before (No Context)
                    </div>
                    <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 11 }}>
{`Root Cause: Step 0 failed: execution failed

Execution:
Step 16 execution failed`}
                    </div>
                  </div>
                  <div className={styles.comparisonGood}>
                    <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                      <i className="fas fa-check-circle" /> After (Full Context)
                    </div>
                    <div className={styles.codeBlock} style={{ margin: '8px 0', fontSize: 11 }}>
{`Root Cause: I found the problem — Step 16 failed:
Option 'External Employee' in 'Resource Request
Type' dropdown not visible.

Failed Step Details:
Action: Select 'External Employee' from 'Resource
  Request Type' dropdown list
Script Diagnosis: deo_option.wait_for(state="visible")
  timed out — the option text does not exist in the
  dropdown panel. Possible causes:
  1. The option was removed or renamed
  2. The dropdown requires scrolling to reveal option
  3. A previous step changed the page state

Historical Pattern:
Step 16 first occurrence. No historical pattern.

Quick Fix:
1. Verify 'External Employee' still exists as an option
2. Check if a previous selection filters available
   options (cascading dropdown)
3. Add scroll-into-view before selecting`}
                    </div>
                  </div>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 5: Engineering Rules ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-gavel" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Engineering Rules for Error Context</div>
                  <div className={styles.sectionSubtitle}>Rules we enforce to ensure every error tells a story</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.checklist}>
                  {[
                    { pass: true, text: 'RULE 1: Every failed step MUST write DebugInfo with Severity=Error, correct StepNo, and extracted ActualValue' },
                    { pass: true, text: 'RULE 2: ActualValue must contain the EXTRACTED error message, not the raw JSON. Use ExtractErrorFromJson() to parse {"status":"failed","error":"..."}' },
                    { pass: true, text: 'RULE 3: Detail must include the step Action + the generated script (or MCP tool name + args)' },
                    { pass: true, text: 'RULE 4: All DebugInfo string fields must be truncated to their DB column limits (Message: 1000, Detail: 2000, ActualValue: 500, ExpectedValue: 500)' },
                    { pass: true, text: 'RULE 5: DebugInfo write failures must log the INNER exception, not just the outer message' },
                    { pass: true, text: 'RULE 6: The analysis rule engine must filter out Info-level noise (BrowserLifecycle, Container) from RootCause and QuickFix' },
                    { pass: true, text: 'RULE 7: QuickFix must only include entries with Severity >= Warn AND StepNo > 0' },
                    { pass: true, text: 'RULE 8: The causal chain must start with "I found the problem — Step N failed: [specific error]", not "Step 0 failed: execution failed"' },
                    { pass: true, text: 'RULE 9: ExecutionTrace must be loaded and included in the analysis report as a Timeline section' },
                    { pass: true, text: 'RULE 10: Historical pattern check must query previous runs for the same step+error combination' },
                  ].map((item, i) => (
                    <div key={i} className={styles.checkItem}>
                      <i className={`fas ${item.pass ? 'fa-check-circle' : 'fa-times-circle'} ${styles.checkIcon} ${item.pass ? styles.checkPass : styles.checkFail}`} />
                      <span>{item.text}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The DebugInfo Write Failure Trap</div>
                  We discovered that when <code>ActualValue</code> exceeds the DB column limit (NVARCHAR 500), EF Core silently fails
                  with "An error occurred while saving the entity changes." The DebugInfo is lost, and the analysis returns
                  "no DebugInfo data" — making a real failure look like a monitoring gap.
                  <strong> Always truncate before writing, and always log inner exceptions on DB write failures.</strong>
                </div>
              </div>
            </div>

            {/* ─── Section 6: Analysis Report Structure ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-file-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Analysis Report Structure</div>
                  <div className={styles.sectionSubtitle}>The 6-segment report that makes failures actionable</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Segment</th>
                      <th>Purpose</th>
                      <th>Data Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>Error</span></td>
                      <td>Concise one-line-per-failure summary</td>
                      <td>DebugInfo Error entries</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>Failed Step Details</span></td>
                      <td>Action + script diagnosis + expected/actual</td>
                      <td>DebugInfo Detail + DiagnoseScript()</td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>Timeline</span></td>
                      <td>Step start/end times, durations, status</td>
                      <td>ExecutionTrace</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Previous Steps</span></td>
                      <td>Which steps passed before first failure</td>
                      <td>DebugInfo all entries</td>
                    </tr>
                    <tr>
                      <td>5</td>
                      <td><span className={`${styles.tag} ${styles.tagPurple}`}>Historical Pattern</span></td>
                      <td>Recurring failure patterns across runs</td>
                      <td>TestCaseRunHistory</td>
                    </tr>
                    <tr>
                      <td>6</td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>Quick Fix</span></td>
                      <td>Rule-based actionable suggestions</td>
                      <td>DebugInfo Suggestion + rule engine</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Trae-Style "I Found the Bug" Pattern</div>
                  The RootCause always starts with <code>"I found the problem — Step N failed: [specific error]"</code>.
                  This mirrors how Trae IDE presents findings: a clear, confident statement of the root cause,
                  followed by supporting evidence. No hedging, no "maybe it's this or that."
                  The AI can then build on this certainty to suggest a fix.
                </div>
              </div>
            </div>

            {/* ─── Section 7: Trigger Mechanism ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-play-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>When Does Analysis Trigger?</div>
                  <div className={styles.sectionSubtitle}>Automatic analysis on every failure — no manual intervention needed</div>
                </div>
              </div>

              <div className={styles.flowDiagram}>
                <div className={styles.flowRow}>
                  <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                    <i className="fas fa-bolt" /> Test Run Fails
                  </div>
                  <div className={styles.flowArrow}>→</div>
                  <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                    <i className="fas fa-database" /> DebugInfo Written
                  </div>
                  <div className={styles.flowArrow}>→</div>
                  <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                    <i className="fas fa-cogs" /> TriggerAnalysisAsync
                  </div>
                  <div className={styles.flowArrow}>→</div>
                  <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                    <i className="fas fa-check" /> Report Cached in DB
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code-branch" style={{ color: '#0066ff' }} /> Two Execution Paths
                </div>
                <div className={styles.cardBody}>
                  <div style={{ marginBottom: 12 }}>
                    <span className={`${styles.tag} ${styles.tagBlue}`}>AutoJob Path</span>
                    <span style={{ marginLeft: 8 }}>UpdateTestCaseRunResultToBatchDetailJob → on failure → TriggerAnalysisAsync</span>
                  </div>
                  <div>
                    <span className={`${styles.tag} ${styles.tagGreen}`}>DirectRun Path</span>
                    <span style={{ marginLeft: 8 }}>TestCaseController.TryDirectRunOrchestratorAsync → on failure → TriggerAnalysisAsync</span>
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Lesson Learned: Both Paths Must Trigger Analysis</div>
                  We initially only had TriggerAnalysisAsync in the AutoJob path. When users ran tests directly (DirectRun),
                  failures were silently ignored — no analysis, no report. <strong>Every failure path must trigger analysis.</strong>
                </div>
              </div>
            </div>

            {/* ─── Section 8: Checklist ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-clipboard-check" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Error Context Checklist for Developers</div>
                  <div className={styles.sectionSubtitle}>When adding new error reporting, verify each item</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.checklist}>
                  {[
                    { pass: true, text: 'Does the error message include the specific element/value that failed (not just "execution failed")?' },
                    { pass: true, text: 'Does the error include the StepNo so it can be correlated to the test action?' },
                    { pass: true, text: 'Is the ActualValue extracted from JSON (not the raw JSON string)?' },
                    { pass: true, text: 'Is the Detail field populated with the step action + generated script?' },
                    { pass: true, text: 'Are all string fields truncated to fit DB column limits before writing?' },
                    { pass: true, text: 'Does the DB write failure path log the inner exception?' },
                    { pass: true, text: 'Does the analysis rule engine filter out Info-level noise from RootCause?' },
                    { pass: true, text: 'Does the QuickFix only include step-level suggestions (StepNo > 0)?' },
                    { pass: true, text: 'Is ExecutionTrace loaded and included as a Timeline in the report?' },
                    { pass: true, text: 'Is the historical pattern checked for recurring failures?' },
                    { pass: true, text: 'Does the RootCause start with "I found the problem — Step N failed: [specific error]"?' },
                    { pass: true, text: 'Is TriggerAnalysisAsync called on BOTH AutoJob and DirectRun failure paths?' },
                  ].map((item, i) => (
                    <div key={i} className={styles.checkItem}>
                      <i className={`fas fa-check-circle ${styles.checkIcon} ${styles.checkPass}`} />
                      <span>{item.text}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* ─── Section 9: Implementation Review ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-clipboard-check" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Implementation Review: Code vs. Documentation</div>
                  <div className={styles.sectionSubtitle}>OpenSpec audit — every doc claim verified against source code</div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-search ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Full Spec: MCPPlaywright-Guide-Implementation-Review-Spec.md</div>
                  This section summarizes the OpenSpec review. The complete spec with phased fix plans is in the backend project root.
                </div>
              </div>

              {/* ─── FIXED: Architecture Gap ─── */}
              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>FIXED: oneforma_tools.py Now Uses register_nl_tools()</div>
                  <div style={{ lineHeight: 1.8 }}>
                    Previously, <code>oneforma_tools.py</code> had its own copies of all 19 common tools with stale, unfixed code.
                    Now it calls <code>register_nl_tools(oneforma_mcp)</code> just like the other 3 platforms.
                    All fixes (expected/actual, semantic ancestor walk, docstring format) are now inherited by OneForma automatically.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-check-double" style={{ color: '#00a63e' }} /> Document 1: MCP Tool Self-Healing — nl_tools_registry.py Verified
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Principle</th><th>Status</th><th>Evidence</th></tr>
                  </thead>
                  <tbody>
                    <tr><td>Intent Over Implementation</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>fill_input uses <code>identifier</code> (label text), not CSS selectors</td></tr>
                    <tr><td>5-Level Resolution Chain</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>label[for] → aria-labelledby → placeholder → get_by_text → div:has-text</td></tr>
                    <tr><td>Post-Action Validation</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>get_frontend_validation_error() checks is-error, aria-invalid, :invalid</td></tr>
                    <tr><td>Structured Error Reporting</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>All tools return {"{status, error}"} JSON</td></tr>
                    <tr><td>Context-Aware Fallback</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>Ancestor walk via el-form-item instead of .. chains</td></tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-exclamation-triangle" style={{ color: '#f5222d' }} /> Document 1: Gaps Found
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>#</th><th>Gap</th><th>Severity</th><th>Detail</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>G-0</td>
                      <td><strong>oneforma_tools.py had stale duplicate tools</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                      <td>
                        Deleted 19 duplicate tools from <code>oneforma_tools.py</code>, added <code>register_nl_tools(oneforma_mcp)</code>.
                        Now all 4 platforms use the same shared code.
                      </td>
                    </tr>
                    <tr>
                      <td>G-1</td>
                      <td><strong>verify_ tools don't return expected/actual</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED in nl_tools_registry.py</span></td>
                      <td>All 7 verify_ tools in <code>nl_tools_registry.py</code> now return <code>expected</code> and <code>actual</code> fields on failure. <strong>NOT fixed in oneforma_tools.py duplicate.</strong></td>
                    </tr>
                    <tr>
                      <td>G-2</td>
                      <td><strong>3 verify_ tools missing NL examples</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED in nl_tools_registry.py</span></td>
                      <td>verify_time_correct, verify_field_exist, verify_first_row_column_value_correct now have NL examples in docstrings. <strong>oneforma_tools.py copies already had NL examples.</strong></td>
                    </tr>
                    <tr>
                      <td>G-3</td>
                      <td><strong>select_option uses locator("..")</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED in nl_tools_registry.py</span></td>
                      <td>get_parent_locator in <code>nl_tools_registry.py</code> now uses semantic ancestor walk. <strong>oneforma_tools.py still uses <code>xpath=..</code></strong></td>
                    </tr>
                    <tr>
                      <td>G-4</td>
                      <td><strong>Docstring Returns section misleading</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED in nl_tools_registry.py</span></td>
                      <td>All tool docstrings in <code>nl_tools_registry.py</code> now show {"{status: passed/failed, error: description}"} format. <strong>oneforma_tools.py still shows old upload format.</strong></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* Platform Comparison */}
              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code-branch" style={{ color: '#722ed1' }} /> Platform Tool Registration: Reality Check
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Platform</th><th>Uses register_nl_tools()?</th><th>Has Duplicate Tools?</th><th>Gets Fixes?</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>UPS</strong> (ups_tools.py)</td>
                      <td><span style={{ color: '#00a63e' }}>YES</span></td>
                      <td><span style={{ color: '#00a63e' }}>NO</span></td>
                      <td><span style={{ color: '#00a63e' }}>Auto-inherited from nl_tools_registry.py</span></td>
                    </tr>
                    <tr>
                      <td><strong>Intune</strong> (intune_tools.py)</td>
                      <td><span style={{ color: '#00a63e' }}>YES</span></td>
                      <td><span style={{ color: '#00a63e' }}>NO</span></td>
                      <td><span style={{ color: '#00a63e' }}>Auto-inherited from nl_tools_registry.py</span></td>
                    </tr>
                    <tr>
                      <td><strong>Flow</strong> (flow_tools.py)</td>
                      <td><span style={{ color: '#00a63e' }}>YES</span></td>
                      <td><span style={{ color: '#00a63e' }}>NO</span></td>
                      <td><span style={{ color: '#00a63e' }}>Auto-inherited from nl_tools_registry.py</span></td>
                    </tr>
                    <tr>
                      <td><strong>OneForma</strong> (oneforma_tools.py)</td>
                      <td><span style={{ color: '#00a63e', fontWeight: 700 }}>YES</span></td>
                      <td><span style={{ color: '#00a63e' }}>NO — duplicates removed</span></td>
                      <td><span style={{ color: '#00a63e' }}>Auto-inherited from nl_tools_registry.py</span></td>
                    </tr>
                  </tbody>
                </table>
                <div style={{ marginTop: 12, padding: 12, background: '#f6ffed', borderRadius: 6, fontSize: 13, lineHeight: 1.6, borderLeft: '3px solid #52c41a' }}>
                  <strong>Result:</strong> All 4 platforms now use <code>register_nl_tools()</code>. Every fix (G-1 through G-4) is automatically inherited by all platforms.
                  The <code>oneforma_tools.py</code> file went from ~2300 lines of duplicated code to ~55 lines — a 97% reduction.
                  OneForma-specific tools can be added in the TODO section below.
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-check-double" style={{ color: '#00a63e' }} /> Document 2: Error Context — Verified
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Dimension</th><th>Status</th><th>Evidence</th></tr>
                  </thead>
                  <tbody>
                    <tr><td>What Failed</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>WriteStepDebugInfoAsync writes Action + ActualValue + Detail</td></tr>
                    <tr><td>Why It Failed</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>BuildCausalChain() builds "I found the problem" causal chain</td></tr>
                    <tr><td>When It Failed</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>ExecutionTrace records start/end/duration; Timeline in report</td></tr>
                    <tr><td>What Succeeded Before</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>Timeline shows steps up to first failure</td></tr>
                    <tr><td>What the Script Was Doing</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>DiagnoseScript() identifies timeout sources, networkidle warnings</td></tr>
                    <tr><td>Historical Pattern</td><td><span className={`${styles.tag} ${styles.tagGreen}`}>IMPLEMENTED</span></td><td>BuildHistoricalPatternAsync() queries recent traces</td></tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-check-double" style={{ color: '#00a63e' }} /> Document 2: Engineering Rules — All 10 Verified
                </div>
                <div className={styles.checklist}>
                  {[
                    { pass: true, text: 'RULE 1: Failed step writes DebugInfo with Severity=Error + correct StepNo → DebugInfoCollector.ExecutionFailed()' },
                    { pass: true, text: 'RULE 2: ActualValue extracted via ExtractErrorFromJson() → OrchestratorStepExecutor.cs:968' },
                    { pass: true, text: 'RULE 3: Detail includes Action + MCP Tool + generated script → WriteStepDebugInfoAsync detailParts' },
                    { pass: true, text: 'RULE 4: All string fields truncated (Msg:1000, Detail:2000, Actual:500, Expected:500, Suggest:1000)' },
                    { pass: true, text: 'RULE 5: DB write failure logs inner exception → debugEx.InnerException?.Message' },
                    { pass: true, text: 'RULE 6: Rule engine filters Info-level noise → BuildCausalChain filters StepNo > 0' },
                    { pass: true, text: 'RULE 7: QuickFix only Severity >= Warn + StepNo > 0 → stepLevelErrors filter' },
                    { pass: true, text: 'RULE 8: Causal chain starts with "I found the problem — Step N failed" → BuildCausalChain()' },
                    { pass: true, text: 'RULE 9: ExecutionTrace loaded as Timeline → BuildCopyForAiPrompt includes Timeline section' },
                    { pass: true, text: 'RULE 10: Historical pattern checked → BuildHistoricalPatternAsync()' },
                  ].map((item, i) => (
                    <div key={i} className={styles.checkItem}>
                      <i className={`fas fa-check-circle ${styles.checkIcon} ${styles.checkPass}`} />
                      <span>{item.text}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code-branch" style={{ color: '#0066ff' }} /> Trigger Mechanism — Both Paths Verified
                </div>
                <div className={styles.cardBody}>
                  <div style={{ marginBottom: 8 }}>
                    <span className={`${styles.tag} ${styles.tagBlue}`}>AutoJob</span>
                    <span style={{ marginLeft: 8, color: '#00a63e' }}>✅ UpdateTestCaseRunResultToBatchDetailJob.cs:214 → TriggerAnalysisAsync</span>
                  </div>
                  <div>
                    <span className={`${styles.tag} ${styles.tagGreen}`}>DirectRun</span>
                    <span style={{ marginLeft: 8, color: '#00a63e' }}>✅ TestCaseController.cs:4454 → TriggerAnalysisAsync</span>
                  </div>
                </div>
              </div>
            </div>

            <div className={styles.guideFooter}>
              Error Context Is Information — Intelligent Failure Analysis &middot; Reviewed by 1 PM, 2 BAs, 3 Architects, 2 Test Experts &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 3: Placeholder Safety — Three-Semantics Collision
       *  Author: Product Manager + Architect Team (10 architects consulted)
       *  Audience: Engineers (Run view), AI Coding Tools (Trae/Cursor), H5 readers
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'placeholder-safety' && (
        <>
          {/* Hero */}
          <div className={styles.hero} style={{ background: 'linear-gradient(135deg, #0a2818 0%, #1a4d2e 50%, #0d3c1f 100%)' }}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(0, 166, 62, 0.15)', borderColor: 'rgba(0, 166, 62, 0.3)', color: '#95de64' }}>
                <i className="fas fa-shield-alt" /> Platform Precipitation
              </div>
              <h1>Placeholder Safety —<br />Three-Semantics Collision</h1>
              <p className={styles.heroDesc}>
                Three different semantics share the same <code>{'{}'}</code> symbol across Python → C# boundaries.
                This document captures the root cause, the architectural decision, and the engineering rules
                that prevent an entire class of <code>NameError</code> failures forever.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>

            {/* ─── Section 1: The Incident ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-fire" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Incident: 18/18 Cases Failed in 10 Minutes</div>
                  <div className={styles.sectionSubtitle}>A 100% failure rate that exposed a systemic design flaw</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ marginBottom: 12 }}>
                    On 2026-06-18, 18 consecutive test cases failed within 10 minutes with errors like:
                  </p>
                  <pre style={{ background: '#1a1f36', color: '#ff6b6b', padding: 16, borderRadius: 8, fontSize: 13, overflowX: 'auto' }}>
{`NameError: name 'Action' is not defined
NameError: name 'Start' is not defined
Menu item 'Start' not found in document list`}
                  </pre>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    Root cause: <strong>not a typo</strong>, but a <strong>systemic design flaw</strong> where three
                    different semantics shared the same <code>{'{}'}</code> symbol across language boundaries.
                  </p>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Core Insight — Three-Semantics Collision ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-lightbulb" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Core Insight: Three-Semantics Collision</div>
                  <div className={styles.sectionSubtitle}>Why this problem is deep, not superficial</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-table" style={{ color: '#0066ff' }} /> The Three Semantics
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Semantic Type</th><th>Example</th><th>Processor</th><th>Should Replace?</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>MCP Placeholder</strong></td>
                      <td><code>{'{title}'}</code></td>
                      <td>Python <code>.replace()</code></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                    </tr>
                    <tr>
                      <td><strong>Python f-string Variable</strong></td>
                      <td><code>f"...{'{variable}'}..."</code></td>
                      <td>Python runtime</td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>NO</span></td>
                    </tr>
                    <tr>
                      <td><strong>JSON Literal</strong></td>
                      <td><code>{'{"status": "passed"}'}</code></td>
                      <td>Python runtime</td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>NO</span></td>
                    </tr>
                    <tr>
                      <td><strong>C# Variable Placeholder</strong></td>
                      <td><code>{'{UserVarName}'}</code></td>
                      <td>C# UnifiedReplacer</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>NO (Python should never see it)</span></td>
                    </tr>
                  </tbody>
                </table>
                <div className={styles.cardBody} style={{ marginTop: 12 }}>
                  <p style={{ marginBottom: 0 }}>
                    <strong>Three syntaxes share the same <code>{'{}'}</code> symbol, crossing Python → C# language boundaries.
                    Collision is inevitable without explicit isolation.</strong>
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-exclamation-triangle" style={{ color: '#f5222d' }} /> How the Bug Manifested
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginBottom: 8 }}>A developer wrote a placeholder inside an f-string using single braces:</p>
                  <pre style={{ background: '#1a1f36', color: '#ff6b6b', padding: 12, borderRadius: 8, fontSize: 12, overflowX: 'auto' }}>
{`sample_code = f"""...{title}..."""  # f-string: {title} is a VARIABLE REFERENCE, not a placeholder
sample_code = sample_code.replace("{title}", "Action")
# Problem: f-string evaluates {title} BEFORE .replace() runs.
# If 'title' variable is undefined → NameError at f-string evaluation time.
# .replace() never even executes.`}
                  </pre>
                  <p style={{ marginTop: 8, marginBottom: 8 }}>
                    The developer's intent was "use <code>{'{title}'}</code> as a placeholder, then replace it with a concrete value",
                    but inside an f-string, single braces <code>{'{}'}</code> are interpreted as <strong>variable references</strong>,
                    not literal text. The f-string tries to look up the variable <code>title</code> immediately,
                    causing <code>NameError</code> before <code>.replace()</code> ever runs.
                  </p>
                  <p style={{ marginTop: 8, marginBottom: 0 }}>
                    <strong>Key distinction:</strong> In a <em>plain</em> string, <code>{'{title}'}</code> is literal text
                    (safe to use as a placeholder). In an <em>f-string</em>, <code>{'{title}'}</code> is a variable reference
                    (must use <code>{'{{title}}'}</code> to produce the literal <code>{'{title}'}</code>).
                  </p>
                </div>
              </div>
            </div>

            {/* ─── Section 3: Architectural Decision — Isolation, Not Unification ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-archway" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architectural Decision: Isolation, Not Unification</div>
                  <div className={styles.sectionSubtitle}>Two syntaxes, two layers, zero interaction</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-layer-group" style={{ color: '#722ed1' }} /> Layer Separation
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Layer</th><th>Placeholder Syntax</th><th>Rationale</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>MCP Python</strong></td>
                      <td><code>{'{var}'}</code> (single brace, plain string)</td>
                      <td>Replaced by <code>.replace()</code> before script execution. Must NOT appear in f-strings.</td>
                    </tr>
                    <tr>
                      <td><strong>C# Backend</strong></td>
                      <td><code>{'{UserVarName}'}</code></td>
                      <td>Existing system. C# <code>{'{}'}</code> does not directly interact with Python <code>{'{}'}</code>.</td>
                    </tr>
                  </tbody>
                </table>
                <div className={styles.cardBody} style={{ marginTop: 12 }}>
                  <p style={{ marginBottom: 0 }}>
                    <strong>This is "isolation", not "unification".</strong> Two syntaxes each manage their own layer.
                    They do not conflict at the <code>GenPhase_TestScript</code> boundary because MCP's
                    <code>{'{var}'}</code> is fully replaced to concrete values before entering C#.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-check-circle" style={{ color: '#00a63e' }} /> Key Confirmation: No Interaction Between Layers
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Scenario</th><th>MCP <code>{'{var}'}</code></th><th>C# <code>{'{UserVarName}'}</code></th><th>Interaction</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>MCP tool generates script</td>
                      <td><span style={{ color: '#00a63e' }}>✅ Replaced to concrete value</span></td>
                      <td><span style={{ color: '#999' }}>❌ Not in Python script</span></td>
                      <td>None</td>
                    </tr>
                    <tr>
                      <td><code>GenPhase_TestScript</code> storage</td>
                      <td><span style={{ color: '#999' }}>❌ Fully replaced, no residual</span></td>
                      <td><span style={{ color: '#00a63e' }}>✅ Contains <code>{'{UserVarName}'}</code> placeholder</span></td>
                      <td>None</td>
                    </tr>
                    <tr>
                      <td>Lock execution time</td>
                      <td><span style={{ color: '#999' }}>❌ Does not pass through MCP</span></td>
                      <td><span style={{ color: '#00a63e' }}>✅ C# UnifiedReplacer replaces</span></td>
                      <td>None</td>
                    </tr>
                  </tbody>
                </table>
                <div className={styles.cardBody} style={{ marginTop: 12 }}>
                  <p style={{ marginBottom: 0 }}>
                    <strong>Conclusion:</strong> The two exist in different stages, different files, and do not directly interact.
                    <code>{'{var}'}</code> completes replacement in Python; <code>{'{UserVarName}'}</code> completes replacement in C#.
                  </p>
                </div>
              </div>
            </div>

            {/* ─── Section 4: The Two Variable Systems ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-project-diagram" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Two Variable Systems (Do Not Confuse)</div>
                  <div className={styles.sectionSubtitle}>MCP parameter substitution ≠ C# user variable substitution</div>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-times-circle" /> COMMON CONFUSION
                  </div>
                  <div style={{ fontSize: 13, color: '#555', lineHeight: 1.7 }}>
                    <p><strong>Mistaken belief:</strong> "The <code>{'{title}'}</code> in MCP tools and the <code>{'{UserVarName}'}</code> in C# are the same variable system."</p>
                    <p><strong>Reality:</strong> They are completely different systems with different sources, lifecycles, and processors.</p>
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-check-circle" /> CORRECT UNDERSTANDING
                  </div>
                  <div style={{ fontSize: 13, color: '#555', lineHeight: 1.7 }}>
                    <p><strong>MCP Parameter Substitution:</strong> NL step → LLM identifies → <code>{'{title}'}</code> replaced with parameter value (e.g., "Action")</p>
                    <p><strong>C# User Variable Substitution:</strong> <code>{'{UserVarName}'}</code> → <code>ResolvedValue</code> (preprocessed, requires DB lookup)</p>
                  </div>
                </div>
              </div>

              <div className={styles.card} style={{ marginTop: 16 }}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-table" style={{ color: '#0066ff' }} /> Side-by-Side Comparison
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Dimension</th><th>MCP Parameter Substitution</th><th>C# User Variable Substitution</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Source</strong></td>
                      <td>LLM extracts from NL step description</td>
                      <td>User-defined variable contracts (In/Out)</td>
                    </tr>
                    <tr>
                      <td><strong>Placeholder</strong></td>
                      <td><code>{'{title}'}</code>, <code>{'{value}'}</code>, etc.</td>
                      <td><code>{'{UserVarName}'}</code></td>
                    </tr>
                    <tr>
                      <td><strong>Processor</strong></td>
                      <td>Python <code>.replace()</code> in MCP tool</td>
                      <td>C# <code>UnifiedExecutionVariableReplacer</code></td>
                    </tr>
                    <tr>
                      <td><strong>Timing</strong></td>
                      <td>At script generation time (before upload)</td>
                      <td>At lock execution time (runtime)</td>
                    </tr>
                    <tr>
                      <td><strong>Preprocessing</strong></td>
                      <td>None (LLM provides value directly)</td>
                      <td><code>BuiltinVariableManager</code> generates <code>ResolvedValue</code> (timestamp, guid, etc.)</td>
                    </tr>
                    <tr>
                      <td><strong>Storage</strong></td>
                      <td>Not stored (replaced before storage)</td>
                      <td>Stored in <code>GenPhase_TestScript</code> as placeholder</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 5: Lock Script Independence ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-lock" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Lock Script Independence: Snapshot at Lock Time</div>
                  <div className={styles.sectionSubtitle}>Lock = "freeze". Frozen scripts should execute independently.</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code-branch" style={{ color: '#722ed1' }} /> Three-Field Division of Labor
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Field</th><th>Content</th><th>When Written</th><th>Purpose</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>GenPhase_TestScript</code></td>
                      <td>Template with <code>{'{UserVarName}'}</code> placeholders</td>
                      <td>After Run from start success, by <code>GenPhaseProcessor</code> reverse replacement</td>
                      <td>Reusable template for future runs</td>
                    </tr>
                    <tr>
                      <td><code>TestScript</code></td>
                      <td>Snapshot with variables replaced</td>
                      <td>By <code>LockVariableReplacementService</code> at runtime</td>
                      <td>Actual execution script</td>
                    </tr>
                    <tr>
                      <td><code>TestSteps</code></td>
                      <td>NL step text</td>
                      <td>Copied directly at lock time</td>
                      <td>Step description</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-exchange-alt" style={{ color: '#0066ff' }} /> Two-Phase Flow
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginBottom: 8 }}><strong>Phase 1 — Lock Time:</strong></p>
                  <pre style={{ background: '#f6f8fa', padding: 12, borderRadius: 8, fontSize: 12, overflowX: 'auto', margin: 0 }}>
{`BatchLockProcessor
  → source.GenPhase_TestScript (with placeholders) copied to lock table
  → NO replacement (comment: "No additional replacement needed")`}
                  </pre>
                  <p style={{ marginTop: 16, marginBottom: 8 }}><strong>Phase 2 — Run Standard Time:</strong></p>
                  <pre style={{ background: '#f6f8fa', padding: 12, borderRadius: 8, fontSize: 12, overflowX: 'auto', margin: 0 }}>
{`LockVariableReplacementService.ReplaceVariablesInLockScriptsAsync
  → Read GenPhase_TestScript (with {UserVarName} placeholders)
  → UnifiedExecutionVariableReplacer.ReplaceAll (replace {UserVarName} → ResolvedValue)
  → Write to TestScript field
  → OrchestratorPhaseExecutor.PopulateLockedStepScriptsAsync
      → Prefer TestScript (snapshot), fallback to GenPhase_TestScript`}
                  </pre>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-shield-alt" style={{ color: '#00a63e' }} /> The "Lock = Freeze" Principle
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginBottom: 0 }}>
                    <strong>Before:</strong> Lock script (<code>GenPhase_TestScript</code>) stored <code>{'{UserVarName}'}</code>,
                    replaced at runtime. <code>TestScript</code> might be empty (dependent on fallback).
                  </p>
                  <p style={{ marginTop: 8, marginBottom: 0 }}>
                    <strong>After (target state):</strong> Lock time generates <code>TestScript</code> snapshot,
                    runtime zero replacement. <code>GenPhase_TestScript</code> remains as template (for diff),
                    <code>TestScript</code> has all variables replaced.
                  </p>
                  <p style={{ marginTop: 8, marginBottom: 0 }}>
                    This aligns with Lock semantics: <strong>Lock means "freeze", and frozen scripts should execute independently</strong>
                    without runtime variable lookup.
                  </p>
                </div>
              </div>
            </div>

            {/* ─── Section 6: Engineering Rules ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-gavel" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Engineering Rules (Mandatory)</div>
                  <div className={styles.sectionSubtitle}>Follow these rules to prevent the entire class of failures</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.checklist}>
                  {[
                    { pass: true, text: 'RULE 1: MCP placeholders use {var} (single brace) in PLAIN strings only. In plain strings, {var} is literal text, safe for .replace().' },
                    { pass: true, text: 'RULE 2: In f-strings, {var} (single brace) is a VARIABLE REFERENCE. Use {{var}} (double brace) only to produce the literal {var} text.' },
                    { pass: true, text: 'RULE 3: JSON literals use {"key": "value"} (single brace) in PLAIN strings. In f-strings, escape to {{"key": "value"}} to produce literal JSON braces.' },
                    { pass: true, text: 'RULE 4: C# variable placeholders {UserVarName} must NEVER appear in MCP Python scripts. They only exist in GenPhase_TestScript.' },
                    { pass: true, text: 'RULE 5: After .replace("{var}", value), the generated script must NOT contain {var} residual. AST validation enforces this.' },
                    { pass: true, text: 'RULE 6: encode_custom_code() runs ast.parse() + undefined variable detection. Scripts with NameError candidates are rejected before upload.' },
                    { pass: true, text: 'RULE 7: Lock scripts (TestScript field) must not contain {UserVarName} residual after UnifiedReplacer. Residual detection logs warning.' },
                    { pass: true, text: 'RULE 8: When writing sample_code, ask: Is this string plain (use {var} as placeholder) or f-string (use {var} for variable, {{var}} for literal)?' },
                  ].map((item, i) => (
                    <div key={i} className={styles.checkItem}>
                      <i className={`fas fa-check-circle ${styles.checkIcon} ${styles.checkPass}`} />
                      <span>{item.text}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* ─── Section 7: AST Validation Defense ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-shield-virus" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>AST Validation: Compile-Time Safety Net</div>
                  <div className={styles.sectionSubtitle}>Catch undefined variables before script execution</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code" style={{ color: '#0066ff' }} /> How It Works
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginBottom: 8 }}><code>encode_custom_code()</code> now runs AST validation after placeholder replacement:</p>
                  <pre style={{ background: '#1a1f36', color: '#95de64', padding: 12, borderRadius: 8, fontSize: 12, overflowX: 'auto', margin: 0 }}>
{`def _validate_generated_script(code: str) -> None:
    tree = ast.parse(code)  # 1. Syntax check
    # 2. Collect defined names (builtins + script locals)
    #    - Function args, assignments, for targets
    #    - except Exception as e
    #    - imports
    # 3. Check all Name nodes (Load context)
    #    - If name not in defined_names → ValueError
    #    - Logs: "Undefined variable 'X' — likely placeholder residual"`}
                  </pre>
                  <p style={{ marginTop: 12, marginBottom: 0 }}>
                    <strong>Result:</strong> A script with <code>{'{Action}'}</code> residual (from buggy <code>{'{{title}}'}</code>)
                    is rejected at generation time with a clear error message, <strong>never</strong> reaching execution.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-check-double" style={{ color: '#00a63e' }} /> Validation Test Results
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Test Case</th><th>Expected</th><th>Result</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Fixed version (no <code>{'{{xxx}}'}</code> misuse)</td>
                      <td>Pass validation</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>PASS</span></td>
                    </tr>
                    <tr>
                      <td>Buggy version (<code>{'{Action}'}</code> in f-string)</td>
                      <td>Reject with ValueError</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>DETECTED</span></td>
                    </tr>
                    <tr>
                      <td>f-string with correct Python variable (<code>{'{user_option}'}</code>)</td>
                      <td>Pass validation</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>PASS</span></td>
                    </tr>
                    <tr>
                      <td><code>except Exception as e</code></td>
                      <td>Pass validation (e is defined)</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>PASS</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 8: Platform Precipitation ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-trophy" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Platform Precipitation: Continuous Accumulation</div>
                  <div className={styles.sectionSubtitle}>Every systemic bug becomes a platform-level rule</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-history" style={{ color: '#722ed1' }} /> Precipitation History
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>#</th><th>Systemic Bug</th><th>Precipitated As</th><th>Status</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td>Icon recognition scattered across tools</td>
                      <td>Unified <code>anticon-ellipsis</code> handling</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>DONE</span></td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td>Popup handling duplicated per platform</td>
                      <td>Unified <code>_dismiss_popups</code> with priority rules</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>DONE</span></td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td>Three-semantics collision (<code>{'{}'}</code> overload)</td>
                      <td>AST validation + engineering rules (this document)</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>DONE</span></td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td>Lock script runtime dependency</td>
                      <td>Lock-time snapshot (P4, future)</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>PLANNED</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-sync-alt" style={{ color: '#0066ff' }} /> Continuous Precipitation Mechanism
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginBottom: 8 }}><strong>When a systemic bug is found:</strong></p>
                  <ol style={{ paddingLeft: 20, fontSize: 13, color: '#555', lineHeight: 1.8, marginBottom: 0 }}>
                    <li>Root cause analysis (not just patch the symptom)</li>
                    <li>Document as platform-level rule (this H5 guide)</li>
                    <li>CI gate (AST validation, unit tests)</li>
                    <li>Continuous monitoring (MCP Server logs + backend logs)</li>
                    <li>AI coding tool reference (this document is consumable by Trae/Cursor)</li>
                  </ol>
                </div>
              </div>
            </div>

            {/* ─── Section 9: AI Coding Tool Reference ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-robot" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>AI Coding Tool Reference</div>
                  <div className={styles.sectionSubtitle}>Copy-paste rules for Trae, Cursor, and other AI assistants</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-clipboard" style={{ color: '#0066ff' }} /> Quick Rules for AI Assistants
                </div>
                <div className={styles.cardBody}>
                  <pre style={{ background: '#1a1f36', color: '#e6e6e6', padding: 16, borderRadius: 8, fontSize: 12, overflowX: 'auto', margin: 0 }}>
{`# When writing MCP tool sample_code in Python:

# ✅ CORRECT: Placeholder in plain string (single brace = literal text)
sample_code = """page.locator("{title}")"""
sample_code = sample_code.replace("{title}", title)

# ✅ CORRECT: Python variable in f-string (single brace = variable interpolation)
sample_code = f"""page.get_by_text("{user_option}")"""  # user_option must be a defined variable

# ✅ CORRECT: JSON literal in plain string (single brace = literal text)
sample_code = """return json.dumps({"status": "passed"})"""

# ✅ CORRECT: JSON literal in f-string (double brace = escaped literal brace)
sample_code = f"""return json.dumps({{"status": "passed"}})"""

# ❌ WRONG: Single brace placeholder in f-string (treated as variable reference!)
sample_code = f"""page.locator("{title}")"""  # {title} is a VARIABLE REFERENCE, not a placeholder
# If 'title' is undefined → NameError at f-string evaluation, .replace() never runs

# ❌ WRONG: Double brace in plain string (placeholder won't be replaced!)
sample_code = """page.locator(f"{{title}}")"""  # {{title}} is literal {{title}}, .replace("{title}") won't match

# RULE: - Plain strings: use single braces {var} for placeholders and JSON literals.
#       - f-strings: use double braces {{var}} to produce literal {var},
#         or single braces {var} for actual variable interpolation.`}
                  </pre>
                </div>
              </div>
            </div>

            <div className={styles.guideFooter}>
              Placeholder Safety — Three-Semantics Collision &middot; Reviewed by 1 PM + 10 Architects &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 3.5: Script Trimming — From sample_code to Executable Bytecode
       *  The pipeline: dedent → indent → base64 → preamble injection → execute
       *  Designed for V2 Builder: 1 PO + 2 BA perspectives
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'script-trimming' && (
        <>
          {/* Hero */}
          <div className={styles.hero} style={{ background: 'linear-gradient(135deg, #1a1f36 0%, #2d1b69 50%, #1a1f36 100%)' }}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge} style={{ background: 'rgba(124, 77, 255, 0.15)', borderColor: 'rgba(124, 77, 255, 0.3)', color: '#b37feb' }}>
                <i className="fas fa-cut" /> Script Preprocessing
              </div>
              <h1>Script Trimming —<br />From sample_code to Executable Bytecode</h1>
              <p className={styles.heroDesc}>
                The MCP tool registry declares intent as <code>sample_code</code>. Before Playwright executes it,
                a 4-stage pipeline <strong>trims, indents, encodes, and optionally injects a preamble</strong>.
                One wrong indentation or a wrongly-injected click can break an entire case.
                This document defines the contract — reviewed by 1 PO and 2 BAs.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-calendar" /> Updated 2026-06-29</span>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-users" /> 1 PO · 2 BA · V2 Builder</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-bug" /> Lessons from the Step12 Incident</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>

            {/* ─── Section 1: The Pipeline — PO View ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-project-diagram" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>PO View — Why Script Trimming Is a Product Concern</div>
                  <div className={styles.sectionSubtitle}>A 4-stage pipeline that decides whether a case lives or dies</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#722ed1' }}>
                  <i className="fas fa-bullhorn" style={{ marginRight: 6 }} />
                  PO View — Business Impact
                </h4>
                <p>
                  Script trimming is <strong>not</strong> a backend implementation detail. It is the boundary
                  where Natural-Language intent becomes executable Python. A single bug here corrupts every
                  case that flows through the system — not just one step. The Step12 incident (see Section 5)
                  proved that a wrongly-injected <code>click('.ant-select')</code> in a retry preamble
                  destroyed a passing case in under 3 seconds.
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th style={{ width: '25%' }}>Concern</th><th style={{ width: '37%' }}>Without This Document</th><th style={{ width: '38%' }}>With This Contract</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Test stability</strong></td>
                      <td>Intermittent failures, root cause buried in Python string escaping</td>
                      <td>Predictable: every stage is a typed, testable function</td>
                    </tr>
                    <tr>
                      <td><strong>Onboarding</strong></td>
                      <td>3+ days to understand <code>encode_custom_code</code> end-to-end</td>
                      <td>1 hour: read this doc, then touch only <code>sample_code</code></td>
                    </tr>
                    <tr>
                      <td><strong>Failure attribution</strong></td>
                      <td>"It failed somewhere in trimming" — no clear owner</td>
                      <td>Each stage logs a <code>stage=</code> tag; failures point to one stage</td>
                    </tr>
                    <tr>
                      <td><strong>AutoHeal safety</strong></td>
                      <td>Preamble injection can break passing steps (Step12 incident)</td>
                      <td><code>IsPassiveAction</code> gates destructive preambles</td>
                    </tr>
                  </tbody>
                </table>
                <p style={{ marginTop: 12, marginBottom: 0 }}>
                  <strong>PO mandate:</strong> Any change to the trimming pipeline or preamble injection
                  must ship with a unit test in <code>OrchestratorAutoHealPreambleTests</code> —
                  no exceptions.
                </p>
              </div>
            </div>

            {/* ─── Section 2: The 4-Stage Pipeline — BA 1 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-stream" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>BA 1 View — The 4-Stage Trimming Pipeline</div>
                  <div className={styles.sectionSubtitle}>From <code>sample_code</code> string to executable <code>__exec__</code> coroutine</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#1890ff' }}>
                  <i className="fas fa-route" style={{ marginRight: 6 }} />
                  BA 1 — Pipeline Flow
                </h4>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>Stage 1</strong><br />sample_code<br /><small>raw f-string in nl_tools_registry.py</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <strong>Stage 2</strong><br />textwrap.dedent()<br /><small>strip common leading whitespace</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>Stage 3</strong><br />textwrap.indent("        ")<br /><small>unify 8-space indent for try-block</small>
                    </div>
                  </div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>Stage 4a</strong><br />placeholder replace<br /><small>{`{{FAST_TIMEOUT}} -> 5000`}</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <strong>Stage 4b</strong><br />embed in try: template<br /><small>wraps with __exec__ + except</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>Stage 5</strong><br />base64 + ship<br /><small>sent to Playwright</small>
                    </div>
                  </div>
                </div>
                <p style={{ marginTop: 16 }}>
                  <strong>Key insight:</strong> Stages 1–3 are <em>string-shape transformations</em>; Stages 4a–5
                  are <em>semantic transformations</em>. A bug in Stage 1 (inconsistent indentation) cannot be
                  fixed later — <code>dedent</code> computes the <strong>common</strong> prefix, so one extra
                  space on any line survives as 4 extra spaces after <code>indent</code>, producing
                  <code>unexpected indent (&lt;string&gt;, line N)</code>.
                </p>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#52c41a' }}>
                  <i className="fas fa-check-circle" style={{ marginRight: 6 }} />
                  BA 1 — sample_code Authoring Rules
                </h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Rule</th><th>Why</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>R1. First line flush-left</strong></td>
                      <td><code>dedent</code> uses the first non-empty line as the indentation reference</td>
                      <td><code>{`f"""menu_path = "..."\n   ..."""`}</code></td>
                    </tr>
                    <tr>
                      <td><strong>R2. All subsequent lines share the same relative offset</strong></td>
                      <td>A 4-space outlier becomes 12-space after <code>indent("        ")</code> → <code>IndentationError</code></td>
                      <td>try-block body lines keep exactly 4 spaces</td>
                    </tr>
                    <tr>
                      <td><strong>R3. f-string: <code>{'{'}</code> must double to <code>{'{{'}</code> for literals</strong></td>
                      <td>Otherwise Python interpolates and crashes or produces wrong output</td>
                      <td><code>{`{{"status": "passed"}}`}</code> not <code>{`{"status": "passed"}`}</code></td>
                    </tr>
                    <tr>
                      <td><strong>R4. Timeout constants use <code>{`{{FAST_TIMEOUT}}`}</code> placeholders</strong></td>
                      <td>Replaced in Stage 4a; lets ops tune timeouts without code edits</td>
                      <td><code>{`await page.click("...", timeout={{FAST_TIMEOUT}})`}</code></td>
                    </tr>
                    <tr>
                      <td><strong>R5. Always <code>return json.dumps(...)</code></strong></td>
                      <td>The wrapper template appends a default <code>return passed</code>; an early <code>return</code> shadows it</td>
                      <td><code>{`return json.dumps({"status": "failed", ...})`}</code></td>
                    </tr>
                    <tr>
                      <td><strong>R6. No code after <code>return</code></strong></td>
                      <td>Unreachable code triggers AST validators in <code>encode_custom_code</code></td>
                      <td>—</td>
                    </tr>
                  </tbody>
                </table>
                <p style={{ marginTop: 12, marginBottom: 0 }}>
                  <strong>Verification tool:</strong> After editing <code>sample_code</code>, decode the base64
                  from the MCP log and inspect each line's leading spaces:
                </p>
                <pre style={{ background: '#1a1f36', color: '#95de64', padding: 16, borderRadius: 8, fontSize: 12, overflowX: 'auto', marginTop: 8 }}>
{`import base64
decoded = base64.b64decode(b64).decode('utf-8')
for i, line in enumerate(decoded.split('\\n'), 1):
    spaces = len(line) - len(line.lstrip())
    print(f"Line {i}: ({spaces} spaces) |{line}|")`}
                </pre>
              </div>
            </div>

            {/* ─── Section 3: Preamble Injection — BA 2 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-inject" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>BA 2 View — Mandatory Preamble Injection</div>
                  <div className={styles.sectionSubtitle}>When AutoHeal retries a step, an extra script is prepended — this can heal or harm</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#fa8c16' }}>
                  <i className="fas fa-route" style={{ marginRight: 6 }} />
                  BA 2 — Preamble Decision Flow
                </h4>
                <p>
                  When a step fails, <code>OrchestratorStepExecutor</code> reads the DOM audit clue and may
                  prepend a <strong>mandatory preamble</strong> before the original <code>sample_code</code>.
                  Each preamble is classified by <strong>side-effect</strong> — only side-effect-free preambles
                  are safe for every step type.
                </p>

                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>Step fails</strong><br />audit_dom()<br /><small>returns clue string</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>BuildMandatoryPreamble</strong><br />(auditClue, stepAction)<br /><small>classify by keyword</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>IsPassiveAction</strong><br />(stepAction)<br /><small>wait/verify/scroll/...</small>
                    </div>
                  </div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <strong>Preamble side-effect?</strong><br /><small>destructive (click .ant-select) vs safe (wait hidden)</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <strong>Skip or Inject</strong><br />safe → always inject<br />destructive → inject only for active steps
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>Replay step</strong><br />preamble + original<br /><small>executed as one script</small>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#52c41a' }}>
                  <i className="fas fa-check-circle" style={{ marginRight: 6 }} />
                  BA 2 — Preamble Side-Effect Matrix
                </h4>
                <p>
                  Each preamble is one row. "Inject for passive steps" controls whether a preamble runs when the
                  step itself does not perform UI interaction (e.g. <code>Wait 5s</code>).
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Preamble</th>
                      <th>Trigger Keyword in auditClue</th>
                      <th>Side-Effect</th>
                      <th>Inject for Passive Steps?</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Dropdown expand</strong></td>
                      <td><code>"dropdown closed"</code> / <code>"needs click to expand"</code></td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>DESTRUCTIVE</span></td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>NO</span></td>
                      <td>Clicks <code>.ant-select</code>, breaks page state</td>
                    </tr>
                    <tr>
                      <td><strong>Skeleton wait</strong></td>
                      <td><code>"skeleton visible"</code></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>SAFE</span></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                      <td>Pure <code>wait_for_selector(state='hidden')</code></td>
                    </tr>
                    <tr>
                      <td><strong>Spinner wait</strong></td>
                      <td><code>"spinner visible"</code></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>SAFE</span></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                      <td>Pure wait</td>
                    </tr>
                    <tr>
                      <td><strong>Modal dismiss</strong></td>
                      <td><code>"dismiss first"</code></td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>CONDITIONAL</span></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                      <td>Closes blocking overlay — beneficial for all steps</td>
                    </tr>
                    <tr>
                      <td><strong>Table wait</strong></td>
                      <td><code>"no table found"</code></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>SAFE</span></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                      <td>Wait for table to render</td>
                    </tr>
                  </tbody>
                </table>
                <p style={{ marginTop: 12, marginBottom: 0 }}>
                  <strong>Implementation:</strong> <code>OrchestratorStepExecutor.IsPassiveAction(stepAction)</code>
                  returns <code>true</code> when the action starts with <code>wait</code>, <code>waiting</code>,
                  <code>verify</code>, <code>assert</code>, <code>scroll</code>, or <code>navigate</code>.
                  Compound actions like <code>"Click and wait for response"</code> are <em>not</em> passive —
                  the leading verb wins.
                </p>
              </div>

              <div className={styles.infoBox}>
                <h4>
                  <i className="fas fa-code" style={{ marginRight: 6, color: '#0066ff' }} />
                  Reference — IsPassiveAction Source
                </h4>
                <pre style={{ background: '#1a1f36', color: '#95de64', padding: 16, borderRadius: 8, fontSize: 12, overflowX: 'auto' }}>
{`internal static bool IsPassiveAction(string action)
{
    if (string.IsNullOrEmpty(action)) return false;
    string a = action.ToLowerInvariant().Trim();

    if (a.StartsWith("wait"))    return true;  // Wait 5s / Waiting time / wait for
    if (a.StartsWith("waiting"))return true;
    if (a.StartsWith("verify")) return true;  // Verify the table shows 3 rows
    if (a.StartsWith("assert")) return true;  // Assert the button is disabled
    if (a.StartsWith("scroll"))  return true;  // Scroll to bottom
    if (a.StartsWith("navigate"))return true;  // Navigate to URL
    return false;
}`}
                </pre>
              </div>
            </div>

            {/* ─── Section 4: Decision Tree ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Decision Tree — When to Inject, When to Skip</div>
                  <div className={styles.sectionSubtitle}>The exact rules implemented in <code>BuildMandatoryPreambleFromAuditClue</code></div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <pre style={{ background: '#1a1f36', color: '#69db7c', padding: 16, borderRadius: 8, fontSize: 12, overflowX: 'auto', marginBottom: 0 }}>
{`STEP FAILS
  │
  ├─ audit_dom() produces clue string
  │
  ▼
BuildMandatoryPreambleFromAuditClue(clue, stepAction)
  │
  ├─ clue contains "dropdown closed" / "needs click to expand"?
  │     ├─ IsPassiveAction(stepAction) == true?
  │     │     └─ SKIP   (wait/verify/assert/scroll/navigate)
  │     └─ else?
  │           └─ INJECT click('.ant-select')    ← DESTRUCTIVE
  │
  ├─ clue contains "skeleton visible"?
  │     └─ INJECT wait_for_selector('.skeleton-box', state='hidden')   ← SAFE
  │
  ├─ clue contains "spinner visible"?
  │     └─ INJECT wait_for_selector('.spinner', state='hidden')         ← SAFE
  │
  ├─ clue contains "no table found"?
  │     └─ INJECT wait_for_selector('table', state='visible')          ← SAFE
  │
  └─ clue contains "dismiss first"?
        └─ INJECT close('.ant-modal-close')                            ← CONDITIONAL`}
                  </pre>
                </div>
              </div>
            </div>

            {/* ─── Section 5: The Step12 Incident ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-fire" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Case Study — The Step12 Incident</div>
                  <div className={styles.sectionSubtitle}>Why a "passing" Step 11 retry silently broke Step 12</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#f5222d' }}>
                  <i className="fas fa-bug" style={{ marginRight: 6 }} />
                  Incident — A passing step that broke the next one
                </h4>
                <p>
                  On 2026-06-29 a Flow case had two consecutive steps:
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Step</th><th>Action</th><th>Expected Outcome</th></tr>
                  </thead>
                  <tbody>
                    <tr><td><strong>Step 11</strong></td><td>Waiting time 5s</td><td>Just sleep — no UI interaction</td></tr>
                    <tr><td><strong>Step 12</strong></td><td>Click the "Delete" button in the table row</td><td>Open the row's delete confirmation modal</td></tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}>What actually happened</h4>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>Step 11 fails</strong><br />audit: <code>ant-table=0</code><br /><small>table not yet loaded</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>AutoHeal mis-classifies</strong><br />clue says "dropdown closed"<br /><small>needs click to expand</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>Injects click('.ant-select')</strong><br />in Step 11 retry preamble<br /><small>Step 11 was a wait — should skip</small>
                    </div>
                  </div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>Side-effect</strong><br />Select dropdown opens<br /><small>page state corrupted</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>Step 12 runs</strong><br />has-text('Delete') matches<br /><code>ant-btn ant-btn-link ant-btn-sm</code>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>Wrong button clicked</strong><br />table row link button<br /><small>not the modal primary button</small>
                    </div>
                  </div>
                </div>

                <h4 style={{ marginTop: 16 }}>Root cause</h4>
                <p style={{ marginBottom: 0 }}>
                  The original <code>BuildMandatoryPreambleFromAuditClue</code> did not receive
                  <code>stepAction</code>, so it could not tell a <code>wait</code> step from a
                  <code>click</code> step. The destructive <code>dropdown expand</code> preamble was injected
                  indiscriminately. The user observed: <em>"Step 12 didn't click Delete — your judgment was
                  based only on pass/fail status."</em> That feedback reshaped the contract: a step's
                  <strong>semantic type</strong> now gates whether destructive preambles may run.
                </p>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#52c41a' }}>
                  <i className="fas fa-check-circle" style={{ marginRight: 6 }} />
                  Fix — IsPassiveAction gates destructive preambles
                </h4>
                <p>
                  <code>BuildMandatoryPreambleFromAuditClue</code> now takes <code>stepAction</code> as a second
                  parameter. When <code>IsPassiveAction(stepAction)</code> returns <code>true</code>, the
                  destructive <code>dropdown expand</code> preamble is skipped. Safe preambles
                  (skeleton/spinner/table waits) are still injected for passive steps, because they cannot
                  corrupt page state.
                </p>
                <p style={{ marginTop: 12, marginBottom: 0 }}>
                  <strong>Coverage:</strong> 41 unit tests in
                  <code>OrchestratorAutoHealPreambleTests.cs</code> lock the behavior — including
                  compound actions, null inputs, and per-framework dropdown selectors
                  (AntDesign / ElementPlus / FluentUI).
                </p>
              </div>
            </div>

            {/* ─── Section 6: Authoring Checklist ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-tasks" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V2 Builder Authoring Checklist</div>
                  <div className={styles.sectionSubtitle}>For anyone editing <code>nl_tools_registry.py</code> or <code>OrchestratorStepExecutor.cs</code></div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <ul style={{ paddingLeft: 20, marginBottom: 0 }}>
                    <li>{`✓ sample_code first line is flush-left (no leading space)`}</li>
                    <li>{`✓ All lines share consistent relative indentation`}</li>
                    <li>{`✓ Literal braces doubled: {{ }} (not { })`}</li>
                    <li>{`✓ Timeout placeholders use {{FAST_TIMEOUT}} / {{LOAD_TIMEOUT}} / {{NAV_TIMEOUT}}`}</li>
                    <li>{`✓ Every branch ends with return json.dumps(...)`}</li>
                    <li>{`✓ No unreachable code after return`}</li>
                    <li>{`✓ After editing, decode the base64 and verify line-by-line leading spaces`}</li>
                    <li>{`✓ If you add a new preamble keyword, classify its side-effect in the matrix (Section 3)`}</li>
                    <li>{`✓ If the new preamble is DESTRUCTIVE, add an IsPassiveAction gate + a unit test`}</li>
                    <li>{`✓ Run dotnet test --filter OrchestratorAutoHealPreambleTests before merging`}</li>
                  </ul>
                </div>
              </div>
            </div>

          </div>

          {/* Footer */}
          <div className={styles.guideFooter}>
            Script Trimming — From sample_code to Executable Bytecode &middot; Reviewed by 1 PO + 2 BA &middot; V2 Builder 2026
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 4: Tool Refactoring Principles
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'tool-refactoring' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-cogs" /> Architecture Evolution
              </div>
              <h1>Tool Refactoring<br />Principles &amp; Knowledge</h1>
              <p className={styles.heroDesc}>
                How we evolved from 41 ad-hoc tools to 34 well-structured tools, then to the ultimate
                1 + 3 architecture (1 entry + 3 executors) — reducing LLM decision space by 90% without
                breaking any locked scripts.
              </p>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ═══ Section 0: MCP Tool Governance — 39 → 1 + 3 (Latest Evolution) ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-stream" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>MCP Tool Governance: 39 → 1 + 3</div>
                  <div className={styles.sectionSubtitle}>
                    From 39 ad-hoc tools to 1 unified entry + 3 context executors — LLM shifts from "picking tools" to "filling parameters"
                  </div>
                </div>
              </div>

              {/* ── PO Perspective: The Problem ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#fa541c' }}>
                  <i className="fas fa-bullhorn" style={{ marginRight: 6 }} />
                  Product View — Why 39 Tools Became a Liability
                </h4>
                <p>
                  <strong>Status:</strong> Approved (2026-06-19) &nbsp;|&nbsp; <strong>Priority:</strong> P1 &nbsp;|&nbsp;
                  <strong>Reviewers:</strong> 1 PO · 2 BA · Architecture Team
                </p>
                <p>
                  As the test suite scaled to 200+ cases, the LLM had to choose among <strong>39 tools</strong> for every single step.
                  When a user says <em>"Click the Submit button"</em>, the LLM must pick from:
                  <code style={{ display: 'block', background: '#fafafa', padding: 8, borderRadius: 4, marginTop: 6, fontSize: 11 }}>
                    click_button / click_icon / click_flow_icon / navigate_menu / fill_input /<br />
                    select_option / check_option / verify_text / verify_title / wait_for_element /<br />
                    table_first_row_click / table_first_row_action_click / table_navigation_click /<br />
                    drag_scroll_bar_bottom / close_page / keyboard_input / ... (39 total)
                  </code>
                </p>
                <p>
                  <strong>The failure pattern:</strong> Wrong tool selected → retry → timeout → test fails → false negative.
                  Tool-selection accuracy became the bottleneck, not execution logic.
                </p>
              </div>

              {/* ── BA 1 Perspective: Before vs After ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#1890ff' }}>
                  <i className="fas fa-route" style={{ marginRight: 6 }} />
                  BA View — User Journey: Before vs After
                </h4>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th style={{ width: '20%' }}>Aspect</th>
                      <th style={{ width: '40%' }}>Before (39 Tools)</th>
                      <th style={{ width: '40%' }}>After (1 + 3)</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>LLM Task</strong></td>
                      <td>Pick 1 tool from 39 options</td>
                      <td>Fill 4 parameters: <code>action</code>, <code>type</code>, <code>context</code>, <code>label</code></td>
                    </tr>
                    <tr>
                      <td><strong>Example: "Click Submit"</strong></td>
                      <td>LLM must decide: <code>click_button</code>? <code>click_button_or_text_or_breadcrumb</code>? <code>click_icon</code>?</td>
                      <td>LLM fills: <code>action="click"</code>, <code>context="page"</code>, <code>type="button"</code>, <code>label="Submit"</code></td>
                    </tr>
                    <tr>
                      <td><strong>Failure Mode</strong></td>
                      <td>Wrong tool → retry → timeout (30s wasted)</td>
                      <td>Wrong parameter → executor handles fallback internally (0s wasted)</td>
                    </tr>
                    <tr>
                      <td><strong>Cognitive Load</strong></td>
                      <td>High — LLM must memorize 39 tool signatures</td>
                      <td>Low — LLM fills a 4-field JSON template</td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}>Concrete Example</h4>
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ flex: 1, minWidth: 280, background: '#fff1f0', borderRadius: 6, padding: 12, border: '1px solid #ffa39e' }}>
                    <div style={{ fontWeight: 600, color: '#f5222d', marginBottom: 8 }}>
                      <i className="fas fa-times-circle" style={{ marginRight: 6 }} />Before
                    </div>
                    <div style={{ fontSize: 11, fontFamily: 'monospace', color: '#333' }}>
                      User: "Click the Submit button"<br />
                      LLM: picks click_button? or click_button_or_text?<br />
                      → Wrong choice → retry → 30s timeout<br />
                      → Test FAILS (false negative)
                    </div>
                  </div>
                  <div style={{ flex: 1, minWidth: 280, background: '#f6ffed', borderRadius: 6, padding: 12, border: '1px solid #b7eb8f' }}>
                    <div style={{ fontWeight: 600, color: '#52c41a', marginBottom: 8 }}>
                      <i className="fas fa-check-circle" style={{ marginRight: 6 }} />After
                    </div>
                    <div style={{ fontSize: 11, fontFamily: 'monospace', color: '#333' }}>
                      User: "Click the Submit button"<br />
                      LLM fills: action="click", context="page",<br />
                      &nbsp;&nbsp;type="button", label="Submit"<br />
                      → PageExecutor handles it → 0.5s<br />
                      → Test PASSES
                    </div>
                  </div>
                </div>
              </div>

              {/* ── BA 2 Perspective: Technical Architecture ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#722ed1' }}>
                  <i className="fas fa-project-diagram" style={{ marginRight: 6 }} />
                  BA View — Architecture: 1 Entry + 3 Executors
                </h4>
                <p>
                  The <code>structured_intent_executor</code> is the single entry point. It parses the StructuredIntent JSON
                  and dispatches to one of 3 context-specific executors based on <code>target.semantic_locator.context</code>:
                </p>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Executor</th>
                      <th>context</th>
                      <th>Responsibility</th>
                      <th>Example Operations</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>PageExecutor</code></td>
                      <td><code>page</code></td>
                      <td>Page-level operations (global buttons, links, icons, navigation, verification)</td>
                      <td>Click "Submit" button, verify page title, navigate menu</td>
                    </tr>
                    <tr>
                      <td><code>FormExecutor</code></td>
                      <td><code>form</code></td>
                      <td>Form operations (inputs, dropdowns, checkboxes, submit, verify)</td>
                      <td>Fill "Project Name" input, select "Status" dropdown, submit form</td>
                    </tr>
                    <tr>
                      <td><code>TableExecutor</code></td>
                      <td><code>table</code></td>
                      <td>Table operations (row/column clicks, ellipsis menu, cell fill)</td>
                      <td>Click first row "Action" column link, click ellipsis → "Delete"</td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}>Dispatch Flow</h4>
                <div style={{ background: '#fafafa', borderRadius: 6, padding: 12, fontFamily: 'monospace', fontSize: 11, lineHeight: 1.8, overflowX: 'auto' }}>
                  <div style={{ color: '#666' }}>// LLM fills 4 fields → system auto-routes</div>
                  <div><span style={{ color: '#1890ff' }}>structured_intent_executor</span>(intent) {'{'}</div>
                  <div>&nbsp;&nbsp;context = intent.target.semantic_locator.context</div>
                  <div>&nbsp;&nbsp;<span style={{ color: '#fa8c16' }}>if</span> context == <span style={{ color: '#52c41a' }}>"table"</span>: → TableExecutor</div>
                  <div>&nbsp;&nbsp;<span style={{ color: '#fa8c16' }}>elif</span> context == <span style={{ color: '#52c41a' }}>"form"</span>: → FormExecutor</div>
                  <div>&nbsp;&nbsp;<span style={{ color: '#fa8c16' }}>elif</span> context == <span style={{ color: '#52c41a' }}>"page"</span>: → PageExecutor</div>
                  <div>{'}'}</div>
                </div>

                <h4 style={{ marginTop: 16 }}>StructuredIntent Schema (4 Core Fields)</h4>
                <div style={{ background: '#fafafa', borderRadius: 6, padding: 12, fontFamily: 'monospace', fontSize: 11, lineHeight: 1.8, overflowX: 'auto' }}>
                  <div>{'{'}</div>
                  <div>&nbsp;&nbsp;<span style={{ color: '#1890ff' }}>"action"</span>: <span style={{ color: '#52c41a' }}>"click|fill|select|verify|navigate|wait"</span>,</div>
                  <div>&nbsp;&nbsp;<span style={{ color: '#1890ff' }}>"target"</span>: {'{'}</div>
                  <div>&nbsp;&nbsp;&nbsp;&nbsp;<span style={{ color: '#1890ff' }}>"type"</span>: <span style={{ color: '#52c41a' }}>"button|input|link|icon|cell|menu_item|tab"</span>,</div>
                  <div>&nbsp;&nbsp;&nbsp;&nbsp;<span style={{ color: '#1890ff' }}>"semantic_locator"</span>: {'{'}</div>
                  <div>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span style={{ color: '#1890ff' }}>"context"</span>: <span style={{ color: '#52c41a' }}>"page|form|table"</span>,</div>
                  <div>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span style={{ color: '#1890ff' }}>"label"</span>: <span style={{ color: '#52c41a' }}>"Submit|Project Name|Action"</span></div>
                  <div>&nbsp;&nbsp;&nbsp;&nbsp;{'}'}</div>
                  <div>&nbsp;&nbsp;{'}'}</div>
                  <div>{'}'}</div>
                </div>
              </div>

              {/* ── Metrics ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#13c2c2' }}>
                  <i className="fas fa-chart-bar" style={{ marginRight: 6 }} />
                  Impact Metrics
                </h4>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th>Before (39 Tools)</th>
                      <th>After (1 + 3)</th>
                      <th>Change</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>LLM decision space</td>
                      <td>39 tools</td>
                      <td>4 parameters</td>
                      <td style={{ color: '#52c41a', fontWeight: 600 }}>−90%</td>
                    </tr>
                    <tr>
                      <td>Code lines (executor logic)</td>
                      <td>~4,000 lines (scattered across 39 tools)</td>
                      <td>~2,200 lines (3 focused executors)</td>
                      <td style={{ color: '#52c41a', fontWeight: 600 }}>−45%</td>
                    </tr>
                    <tr>
                      <td>Tool-selection failures</td>
                      <td>Common (wrong tool → 30s timeout)</td>
                      <td>Eliminated (no selection needed)</td>
                      <td style={{ color: '#52c41a', fontWeight: 600 }}>Resolved</td>
                    </tr>
                    <tr>
                      <td>Locked script compatibility</td>
                      <td>—</td>
                      <td>Alias mapping preserves old tool names</td>
                      <td style={{ color: '#52c41a', fontWeight: 600 }}>100% compatible</td>
                    </tr>
                    <tr>
                      <td>New tool addition cost</td>
                      <td>Define new tool + register + document + train LLM</td>
                      <td>Add a case in existing executor</td>
                      <td style={{ color: '#52c41a', fontWeight: 600 }}>Minimal</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── Backward Compatibility ── */}
              <div className={styles.infoBox}>
                <h4>
                  <i className="fas fa-shield-alt" style={{ marginRight: 6, color: '#fa8c16' }} />
                  Backward Compatibility — Locked Scripts Safe
                </h4>
                <p>
                  The 39 legacy tools are <strong>not deleted</strong>. They remain registered and functional.
                  <code>OrchestratorToolRouter.cs</code> maps old tool names to new names via <code>ToolAliasMap</code>,
                  ensuring all existing locked scripts continue to work without modification.
                </p>
                <p>
                  <strong>Migration strategy:</strong> New test cases (Run From Start) route through
                  <code>structured_intent_executor</code>. Existing locked scripts keep using legacy tools until
                  they are re-run from start, at which point they adopt the new 1+3 architecture.
                </p>
              </div>

              {/* ── File Inventory ── */}
              <div className={styles.infoBox}>
                <h4>
                  <i className="fas fa-file-code" style={{ marginRight: 6, color: '#1890ff' }} />
                  Implementation Files
                </h4>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Role</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>nl_tools_registry.py</code></td>
                      <td>Entry point — <code>structured_intent_executor</code> tool + dispatch logic</td>
                    </tr>
                    <tr>
                      <td><code>table_executor.py</code></td>
                      <td>TableExecutor — context=table (link/button/icon/menu_item/cell click + fill)</td>
                    </tr>
                    <tr>
                      <td><code>form_executor.py</code></td>
                      <td>FormExecutor — context=form (fill/select/submit/verify/clear/click)</td>
                    </tr>
                    <tr>
                      <td><code>page_executor.py</code></td>
                      <td>PageExecutor — context=page (click/navigate/verify/fill/wait)</td>
                    </tr>
                    <tr>
                      <td><code>OrchestratorToolRouter.cs</code></td>
                      <td>Alias mapping — old tool names → new names (locked script compatibility)</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 1: Refactoring Overview ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-layered-group" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Refactoring Overview: 41 → 34 Tools</div>
                  <div className={styles.sectionSubtitle}>Three-layer architecture with cross-platform sharing</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4>Tool Distribution After Refactoring</h4>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Tool Count</th>
                      <th>Responsibility</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>nl_tools_registry.py</code></td>
                      <td>18</td>
                      <td>Shared tools (registered to all platforms via <code>register_nl_tools()</code>)</td>
                    </tr>
                    <tr>
                      <td><code>flow_tools.py</code></td>
                      <td>16</td>
                      <td>Flow platform-specific tools (subtitle, phoneme, timeline, etc.)</td>
                    </tr>
                    <tr>
                      <td><code>oneforma_tools.py</code></td>
                      <td>0</td>
                      <td>OneForma uses shared tools only (no platform-specific tools)</td>
                    </tr>
                    <tr style={{ fontWeight: 'bold', background: '#f0f7ff' }}>
                      <td>Total</td>
                      <td>34</td>
                      <td>Down from 41 tools (17% reduction through merging)</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 2: Six Refactoring Principles ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-list-ol" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Six Refactoring Principles</div>
                  <div className={styles.sectionSubtitle}>The design rules that guided the refactoring</div>
                </div>
              </div>

              <Collapsible title="Principle 1: Three-Layer Tool Architecture" defaultOpen>
                <div className={styles.infoBox}>
                  <p><strong>Core idea:</strong> Separate tools into shared, platform-specific, and legacy-alias layers.</p>
                  <ul>
                    <li><strong>Shared layer</strong> (<code>nl_tools_registry.py</code>): Cross-platform generic tools. <span style={{ color: '#fa8c16' }}>(Legacy NL tools like <code>fill_input_by_label_or_placeholder</code>, <code>click_button_or_text_or_breadcrumb</code>, <code>navigate_hierarchical_menu</code> are deprecated — replaced by structured <code>FormExecutor</code> / <code>TableExecutor</code> / <code>PageExecutor</code>. They remain in source as commented-out <code># disabled: replaced by ...Executor</code> for historical reference only.)</span></li>
                    <li><strong>Platform-specific layer</strong> (<code>flow_tools.py</code>): Business-specific tools like <code>adjust_subtitle_start_time</code>, <code>click_all_phoneme_button_async</code>. Only registered to the Flow platform.</li>
                    <li><strong>Alias layer</strong> (<code>OrchestratorToolRouter.cs</code>): Maps old tool names to new names, ensuring locked scripts still work.</li>
                  </ul>
                  <p><strong>Benefit:</strong> Eliminates duplicate tool definitions across platform files. Adding a new shared tool automatically makes it available to all platforms.</p>
                </div>
              </Collapsible>

              <Collapsible title="Principle 2: Tool Merging &amp; Consolidation">
                <div className={styles.infoBox}>
                  <p><strong>Core idea:</strong> Merge tools with similar semantics into one parameterized tool.</p>
                  <table className={styles.table}>
                    <thead>
                      <tr><th>Before (Multiple Tools)</th><th>After (One Tool)</th><th>How</th></tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>drag_scroll_bar_to_bottom_async</code><br /><code>drag_scroll_bar_to_top_async</code><br /><code>drag_scroll_bar_to_right_async</code><br /><code>drag_scroll_bar_to_left_async</code></td>
                        <td><code>scroll_page(direction)</code></td>
                        <td>4 → 1, via <code>direction</code> parameter</td>
                      </tr>
                      <tr>
                        <td><code>verify_check_box_checked</code><br /><code>verify_field_exist</code></td>
                        <td><code>verify_element_state</code></td>
                        <td>2 → 1, unified element state verification</td>
                      </tr>
                      <tr>
                        <td><code>verify_drop_down_box_correct</code><br /><code>verify_selected_options_correct</code></td>
                        <td><code>verify_dropdown_options</code></td>
                        <td>2 → 1, unified dropdown verification</td>
                      </tr>
                      <tr>
                        <td><code>table_navigation_click_by_label</code><br /><code>table_navigation_select</code></td>
                        <td><code>table_navigation</code></td>
                        <td>2 → 1, unified table navigation</td>
                      </tr>
                    </tbody>
                  </table>
                  <p><strong>Benefit:</strong> 41 → 34 tools (17% reduction). Less code to maintain, fewer edge cases.</p>
                </div>
              </Collapsible>

              <Collapsible title="Principle 3: Semantic &amp; Generic Naming">
                <div className={styles.infoBox}>
                  <p><strong>Core idea:</strong> Tool names should describe <em>what</em> the tool does, not <em>how</em> or <em>where</em>.</p>
                  <table className={styles.table}>
                    <thead>
                      <tr><th>Before</th><th>After</th><th>Why</th></tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>click_icon_async</code></td>
                        <td><code>click_flow_icon_async</code></td>
                        <td>Clarifies platform ownership (Flow-specific)</td>
                      </tr>
                      <tr>
                        <td><code>fill_input_by_label</code></td>
                        <td><code>fill_input_by_label_or_placeholder</code></td>
                        <td>More generic — supports both label and placeholder</td>
                      </tr>
                      <tr>
                        <td><code>click_button_or_text</code></td>
                        <td><code>click_button_or_text_or_breadcrumb</code></td>
                        <td>Supports breadcrumb navigation too</td>
                      </tr>
                      <tr>
                        <td><code>table_navigation_click_by_label</code></td>
                        <td><code>table_navigation</code></td>
                        <td>Simpler, action is implied by tool name</td>
                      </tr>
                    </tbody>
                  </table>
                  <p><strong>Benefit:</strong> LLM can better match NL steps to tools based on semantic meaning.</p>
                </div>
              </Collapsible>

              <Collapsible title="Principle 4: Alias Mechanism for Backward Compatibility">
                <div className={styles.infoBox}>
                  <p><strong>Core idea:</strong> Never break locked scripts. Map old tool names to new names transparently.</p>
                  <p>The <code>OrchestratorToolRouter.cs</code> maintains a <code>ToolAliasMap</code> dictionary:</p>
                  <pre className={styles.codeBlock}>{`private static readonly Dictionary<string, string> ToolAliasMap = new(StringComparer.OrdinalIgnoreCase)
{
    // P3: Scroll tools (4 → 1)
    { "drag_scroll_bar_to_bottom_async", "scroll_page" },
    { "drag_scroll_bar_to_top_async", "scroll_page" },
    { "drag_scroll_bar_to_right_async", "scroll_page" },
    { "drag_scroll_bar_to_left_async", "scroll_page" },
    // P4: Verify tools (7 → 4)
    { "verify_check_box_checked", "verify_element_state" },
    { "verify_field_exist", "verify_element_state" },
    { "verify_drop_down_box_correct", "verify_dropdown_options" },
    { "verify_selected_options_correct", "verify_dropdown_options" },
    { "verify_text_correct", "verify_value" },
    // P5: Table tools (5 → 4)
    { "table_navigation_click_by_label", "table_navigation" },
    { "table_navigation_select", "table_navigation" },
};

public static string ResolveToolName(string rawName)
{
    if (ToolAliasMap.TryGetValue(rawName, out var newName))
    {
        LogHelper.Info($"[ToolRouter] Alias resolved: {rawName} → {newName}");
        return newName;
    }
    return rawName;
}`}</pre>
                  <p><strong>Benefit:</strong> Locked scripts in the database continue to work without any migration. The router resolves aliases at runtime.</p>
                </div>
              </Collapsible>

              <Collapsible title="Principle 5: Cross-Platform Tool Migration">
                <div className={styles.infoBox}>
                  <p><strong>Core idea:</strong> When a tool is needed by multiple platforms, migrate it to the shared layer.</p>
                  <p><strong>Example:</strong> <code>table_first_row_column_click</code> was originally in <code>flow_tools.py</code> (Flow-only). When OneForma cases also needed it, we migrated it to <code>nl_tools_registry.py</code> as a shared tool.</p>
                  <pre className={styles.codeBlock}>{`# Before: only available in Flow
@flow_mcp.tool()
async def table_first_row_column_click(...): ...

# After: available in all platforms (nl_tools_registry.py)
@mcp.tool()
async def table_first_row_column_click(...): ...

# Registered via register_nl_tools() to:
#   - oneforma_mcp
#   - flow_mcp
#   - other platforms`}</pre>
                  <p><strong>Benefit:</strong> Eliminates "Unknown tool" errors when LLM routes a cross-platform step. Single source of truth.</p>
                </div>
              </Collapsible>

              <Collapsible title="Principle 6: Preserve Platform-Specific Business Tools">
                <div className={styles.infoBox}>
                  <p><strong>Core idea:</strong> Don't over-generalize. Keep business-specific tools in their platform files.</p>
                  <p><strong>Flow-specific tools retained in <code>flow_tools.py</code>:</strong></p>
                  <ul>
                    <li><strong>Subtitle adjustment:</strong> <code>adjust_subtitle_start_time</code>, <code>adjust_subtitle_end_time</code></li>
                    <li><strong>Phoneme operations:</strong> <code>click_all_phoneme_button_async</code></li>
                    <li><strong>Timeline verification:</strong> <code>click_to_verify_the_timeline_async</code></li>
                    <li><strong>Notification management:</strong> <code>notice_exist_click_async</code>, <code>notice_exist_delete_async</code></li>
                    <li><strong>Workspace switching:</strong> <code>switch_work_space_or_switch_setting_async</code></li>
                    <li><strong>Document list menu:</strong> <code>click_document_list_menu_action</code></li>
                    <li><strong>Checkbox/radio:</strong> <code>check_box_radio_async</code>, <code>check_box_radio_select_all</code></li>
                    <li><strong>Time input:</strong> <code>time_input_fill_async</code></li>
                    <li><strong>Length-limited input:</strong> <code>fill_input_with_length</code></li>
                    <li><strong>Title-based button click:</strong> <code>click_button_after_title</code></li>
                    <li><strong>Table row input:</strong> <code>table_first_row_column_input_fill</code></li>
                    <li><strong>Flow icon click:</strong> <code>click_flow_icon_async</code></li>
                  </ul>
                  <p><strong>Benefit:</strong> Business logic stays close to the platform it serves. Shared layer stays clean and generic.</p>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 3: Complete Tool Inventory ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-boxes" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Tool Inventory (1 unified + 14 Flow-specific = 15 active tools)</div>
                  <div className={styles.sectionSubtitle}>1 unified executor (replaces 18 deprecated NL tools) + 14 Flow-specific tools</div>
                </div>
              </div>

              <Collapsible title="Unified Executor (nl_tools_registry.py — 1 active tool, replaces 18 deprecated NL tools)">
                <div className={styles.infoBox}>
                  <div style={{ padding: 12, background: '#fff7e6', border: '1px solid #ffd591', borderRadius: 6, marginBottom: 12 }}>
                    <strong style={{ color: '#d46b08' }}>
                      <i className="fas fa-exclamation-triangle" style={{ marginRight: 6 }} />Architectural Change (2026-Q2):
                    </strong>{' '}
                    The 18 legacy NL tools (<code>fill_input_by_label_or_placeholder</code>,{' '}
                    <code>click_button_or_text_or_breadcrumb</code>,{' '}
                    <code>navigate_hierarchical_menu</code>, <code>table_navigation</code>,{' '}
                    <code>verify_element_state</code>, etc.) are now <strong>commented out</strong> in
                    <code>nl_tools_registry.py</code> (marked <code># disabled: replaced by ...Executor</code>).
                    They are kept only for historical reference. All routing now goes through the unified{' '}
                    <code>structured_intent_executor</code> → dispatches to <code>FormExecutor</code> /{' '}
                    <code>TableExecutor</code> / <code>PageExecutor</code> based on{' '}
                    <code>intent.target.semantic_locator.context</code>.
                  </div>
                  <table className={styles.table}>
                    <thead>
                      <tr><th>#</th><th>Tool Name</th><th>Purpose</th><th>Status</th></tr>
                    </thead>
                    <tbody>
                      <tr><td>1</td><td><code>structured_intent_executor</code></td><td>Unified executor: parses StructuredIntent JSON, dispatches to FormExecutor / TableExecutor / PageExecutor by semantic context</td><td><span style={{ color: '#52c41a' }}>✅ Active</span></td></tr>
                      <tr><td colSpan={4} style={{ background: '#fafafa', fontStyle: 'italic', color: '#8c8c8c', textAlign: 'center' }}>
                        — Deprecated (commented out, kept for reference): —
                      </td></tr>
                      <tr><td>2</td><td><code>fill_input_by_label_or_placeholder</code></td><td>Fill input by label/placeholder</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>3</td><td><code>select_option_from_dropdown_or_radio</code></td><td>Select dropdown / radio</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>4</td><td><code>click_button_or_text_or_breadcrumb</code></td><td>Click button / text / breadcrumb</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>5</td><td><code>close_current_page</code></td><td>Close browser tab</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>6</td><td><code>navigate_hierarchical_menu</code></td><td>Navigate hierarchical menu</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>7</td><td><code>table_navigation</code></td><td>Table pagination</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>8</td><td><code>table_first_row_action_click</code></td><td>First row action click</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>9</td><td><code>table_first_row_column_click</code></td><td>First row column click</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>10</td><td><code>table_search_and_click</code></td><td>Table search and click</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>11</td><td><code>click_icon_async</code></td><td>Click icon by name</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>12</td><td><code>keyboard_input_async</code></td><td>Keyboard input</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>13</td><td><code>verify_time_correct</code></td><td>Verify time value</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>14</td><td><code>verify_element_state</code></td><td>Verify element state</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>15</td><td><code>verify_dropdown_options</code></td><td>Verify dropdown options</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>16</td><td><code>check_option</code></td><td>Check/uncheck checkbox</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>17</td><td><code>upload_file</code></td><td>Upload file</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>18</td><td><code>verify_value</code></td><td>Verify field value</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                      <tr><td>19</td><td><code>verify_first_row_column_value_correct</code></td><td>Verify first row column value</td><td><span style={{ color: '#fa8c16' }}>Deprecated</span></td></tr>
                    </tbody>
                  </table>
                  <p style={{ marginTop: 12, fontSize: 12, color: '#8c8c8c' }}>
                    <i className="fas fa-info-circle" style={{ marginRight: 4 }} />
                    Migration path: LLM Router now parses NL step → StructuredIntent JSON → <code>structured_intent_executor</code>{' '}
                    → dispatches to context-specific executor (<code>FormExecutor</code> / <code>TableExecutor</code> /{' '}
                    <code>PageExecutor</code>) which embeds the universal <code>PROBES_CODE</code> for robust click/verify/recover flows.
                  </p>
                </div>
              </Collapsible>

              <Collapsible title="Flow-Specific Tools (flow_tools.py — 16 tools)">
                <div className={styles.infoBox}>
                  <table className={styles.table}>
                    <thead>
                      <tr><th>#</th><th>Tool Name</th><th>Purpose</th></tr>
                    </thead>
                    <tbody>
                      <tr><td>1</td><td><code>fill_input_with_length</code></td><td>Fill input with specific text length</td></tr>
                      <tr><td>2</td><td><code>click_button_after_title</code></td><td>Click button after a specific title</td></tr>
                      <tr><td>3</td><td><code>click_document_list_menu_action</code></td><td>Click action in document list ellipsis menu</td></tr>
                      <tr><td>4</td><td><code>switch_work_space_or_switch_setting_async</code></td><td>Switch workspace or settings</td></tr>
                      <tr><td>5</td><td><code>notice_exist_click_async</code></td><td>Click existing notification</td></tr>
                      <tr><td>6</td><td><code>notice_exist_delete_async</code></td><td>Delete existing notification</td></tr>
                      <tr><td>7</td><td><code>table_first_row_column_input_fill</code></td><td>Fill input in first row column</td></tr>
                      <tr><td>8</td><td><code>click_flow_icon_async</code></td><td>Click Flow-specific icon</td></tr>
                      <tr><td>9</td><td><code>time_input_fill_async</code></td><td>Fill time input field</td></tr>
                      <tr><td>10</td><td><code>check_box_radio_async</code></td><td>Check checkbox or radio button</td></tr>
                      <tr><td>11</td><td><code>click_to_verify_the_timeline_async</code></td><td>Click to verify timeline</td></tr>
                      <tr><td>12</td><td><code>click_all_phoneme_button_async</code></td><td>Click all phoneme buttons</td></tr>
                      <tr><td>13</td><td><code>adjust_subtitle_start_time</code></td><td>Adjust subtitle start time</td></tr>
                      <tr><td>14</td><td><code>adjust_subtitle_end_time</code></td><td>Adjust subtitle end time</td></tr>
                      <tr><td>15</td><td><code>check_box_radio_select_all</code></td><td>Select all checkboxes/radios</td></tr>
                      <tr><td>16</td><td><code>scroll_page</code></td><td>Scroll page (up/down/left/right)</td></tr>
                    </tbody>
                  </table>
                </div>
              </Collapsible>
            </div>

            {/* ─── Section 4: Rules for Adding New Tools ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Rules for Adding New Tools</div>
                  <div className={styles.sectionSubtitle}>Follow these rules to avoid &quot;code smell&quot; and maintainability issues</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4>Before Adding a New Tool, Ask Yourself:</h4>
                <ol>
                  <li><strong>Can an existing tool handle this?</strong> Check the shared tools first. Maybe a parameter addition is enough.</li>
                  <li><strong>Is this tool platform-specific?</strong> If yes, put it in <code>flow_tools.py</code> or <code>oneforma_tools.py</code>. If no, put it in <code>nl_tools_registry.py</code>.</li>
                  <li><strong>Does the LLM fail to generate correct scripts for this pattern repeatedly?</strong> If yes, a new tool is justified. If it's a one-off, let the LLM handle it.</li>
                  <li><strong>Will this tool be reused?</strong> If it's only used by one case, consider inline scripting instead.</li>
                  <li><strong>Have I added an alias if renaming an existing tool?</strong> Always update <code>ToolAliasMap</code> in <code>OrchestratorToolRouter.cs</code>.</li>
                </ol>

                <h4>Code Quality Requirements:</h4>
                <ul>
                  <li><strong>No &quot;shit mountain&quot; code:</strong> Each tool should be &lt;100 lines. If longer, refactor.</li>
                  <li><strong>Consistent indentation:</strong> <code>sample_code</code> must follow <code>textwrap.dedent()</code> + <code>textwrap.indent()</code> rules (see Placeholder Safety tab).</li>
                  <li><strong>Semantic locators:</strong> Use <code>get_by_role</code>, <code>get_by_label</code>, <code>get_by_text</code> first. Avoid fragile DOM hierarchy locators.</li>
                  <li><strong>Fast-path + fallback:</strong> Use Playwright native waits first, short <code>sleep</code> only as fallback.</li>
                  <li><strong>Return contract:</strong> Always return <code>{"{ 'status': 'passed' }"}</code> or <code>{"{ 'status': 'failed', 'error': '...' }"}</code>.</li>
                  <li><strong>Review before adding:</strong> New tools &gt;50 lines must be reviewed. Don't add 246-line tools without justification.</li>
                </ul>

                <h4>Anti-Patterns to Avoid:</h4>
                <ul>
                  <li><strong>Duplicate tools:</strong> Don't define the same tool in both <code>flow_tools.py</code> and <code>nl_tools_registry.py</code>.</li>
                  <li><strong>Over-parameterization:</strong> Don't add 10 parameters to handle every edge case. Split into multiple tools if needed.</li>
                  <li><strong>Breaking locked scripts:</strong> Never rename a tool without adding an alias. Locked scripts reference old names.</li>
                  <li><strong>Platform-specific logic in shared tools:</strong> Don't put Flow-specific selectors in <code>nl_tools_registry.py</code>.</li>
                </ul>
              </div>
            </div>

            {/* ─── Section 5: Migration Checklist ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-check-double" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Migration Checklist</div>
                  <div className={styles.sectionSubtitle}>When refactoring tools, follow this checklist</div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4>Step-by-Step Migration Process:</h4>
                <ol>
                  <li><strong>Identify the tool to refactor:</strong> Is it duplicated? Poorly named? Too specific?</li>
                  <li><strong>Check locked scripts:</strong> Search the database for references to the old tool name.</li>
                  <li><strong>Design the new tool:</strong> Choose the right layer (shared vs platform-specific).</li>
                  <li><strong>Implement the new tool:</strong> Follow code quality requirements above.</li>
                  <li><strong>Add alias mapping:</strong> Update <code>ToolAliasMap</code> in <code>OrchestratorToolRouter.cs</code>.</li>
                  <li><strong>Test with existing cases:</strong> Run batch tests to verify locked scripts still work.</li>
                  <li><strong>Remove old tool definition:</strong> Only after confirming all cases pass.</li>
                  <li><strong>Update documentation:</strong> Add the tool to the inventory tables in this guide.</li>
                </ol>
              </div>
            </div>

            {/* ─── Section 6: New Project Onboarding — 5-Phase Methodology ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-rocket" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>New Project Onboarding: 5-Phase Methodology</div>
                  <div className={styles.sectionSubtitle}>
                    From Intune practice — seed → DOM audit → run &amp; fix → step derivation → pattern generalization
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4 style={{ color: '#722ed1' }}>
                  <i className="fas fa-lightbulb" style={{ marginRight: 6 }} />
                  Core Insight: Don't Write Perfect Code Upfront — Iterate from Reality
                </h4>
                <p>
                  A new project's executor code is <strong>always wrong on the first try</strong>. The correct approach is
                  not to design everything upfront, but to follow a 5-phase iteration loop:
                  <strong> seed → DOM audit → run &amp; fix → step derivation → pattern generalization</strong>.
                  This methodology was proven with the Intune project (June 2026).
                </p>
              </div>

              {/* ── Phase Overview ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-project-diagram" style={{ marginRight: 6, color: '#1890ff' }} />5 Phases at a Glance</h4>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th style={{ width: '8%' }}>Phase</th>
                      <th style={{ width: '18%' }}>Name</th>
                      <th style={{ width: '24%' }}>Input</th>
                      <th style={{ width: '25%' }}>Output</th>
                      <th style={{ width: '25%' }}>Key Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td>Seed → Initial Skeleton</td>
                      <td>Existing tool code + design principles</td>
                      <td>yaml + executor initial version (probably wrong)</td>
                      <td>Analyze code architecture, infer project structure</td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td>DOM Audit → Calibrate</td>
                      <td>User starts case → audit_dom captures real DOM</td>
                      <td>Corrected selectors, discovered data attributes</td>
                      <td>Compare skeleton vs real DOM, fix wrong locators</td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td>Run &amp; Fix → Expose Bugs</td>
                      <td>Actual case execution logs</td>
                      <td>Failure root cause list</td>
                      <td>Read log → locate failure → fix → re-run (loops multiple rounds)</td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td>Step Derivation → Translate NL to Locators</td>
                      <td>User provides typical operation steps (e.g., 13 steps)</td>
                      <td>Each step's intent + executor route + DOM locator strategy</td>
                      <td>Combine DOM audit results, derive "how to click, how to select, how to fill"</td>
                    </tr>
                    <tr>
                      <td><strong>5</strong></td>
                      <td>Pattern Generalization → From Steps to Patterns</td>
                      <td>Step-by-step derivation results</td>
                      <td>Operation patterns (P1-P7) + wizard flows + pitfall guide</td>
                      <td>Extract common patterns from specific steps, never enumerate cases</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── Phase 1 Detail ── */}
              <Collapsible title="Phase 1: Seed → Initial Skeleton" defaultOpen>
                <div className={styles.infoBox}>
                  <h4>What Happens</h4>
                  <p>
                    User provides existing tool code (e.g., <code>intune_tools.py</code>) and design principles.
                    AI analyzes the architecture and produces initial versions of yaml + executor files.
                    <strong> These are "paper designs" — they haven't touched a real page yet.</strong>
                  </p>
                  <h4>Files Produced</h4>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr><th>File</th><th>Purpose</th><th>Difficulty</th></tr>
                    </thead>
                    <tbody>
                      <tr><td><code>{'{project}'}.yaml</code></td><td>Scan config + operation knowledge base</td><td>⭐⭐⭐</td></tr>
                      <tr><td><code>{'{project}'}_tools.py</code></td><td>MCP tool registration entry (copy template, rename)</td><td>⭐</td></tr>
                      <tr><td><code>{'{project}'}_business_tools.py</code></td><td>Business API tools (can be empty initially)</td><td>⭐</td></tr>
                      <tr><td><code>{'{project}'}_pageexecutor.py</code></td><td>Page-level executor (navigation, clicks)</td><td>⭐⭐⭐</td></tr>
                      <tr><td><code>{'{project}'}_formexecutor.py</code></td><td>Form-level executor (fill, select, toggle)</td><td>⭐⭐</td></tr>
                      <tr><td><code>{'{project}'}_tableexecutor.py</code></td><td>Table-level executor (row click, verify, check)</td><td>⭐⭐</td></tr>
                      <tr><td><code>{'{project}'}_handler.py</code></td><td>Site adapter (popup handling, noise detection)</td><td>⭐</td></tr>
                      <tr><td><code>{'{project}'}_login.py</code></td><td>Login strategy (password / SSO / MFA / cert)</td><td>⭐⭐</td></tr>
                    </tbody>
                  </table>
                  <h4>Registration Points (modify existing files)</h4>
                  <ul>
                    <li><code>main.py</code> — Import + Mount 2 routes</li>
                    <li><code>config_loader.py</code> — Add URL pattern → project name mapping</li>
                    <li><code>nl_tools_registry.py</code> — Add <code>if project=="{'{name}'}"</code> branch in structured_intent_executor</li>
                    <li><code>project_handlers/__init__.py</code> — Register site adapter</li>
                    <li><code>login/__init__.py</code> — Register login strategy</li>
                  </ul>
                </div>
              </Collapsible>

              {/* ── Phase 2 Detail ── */}
              <Collapsible title="Phase 2: DOM Audit → Calibrate Selectors">
                <div className={styles.infoBox}>
                  <h4>What Happens</h4>
                  <p>
                    User starts a test case. AI calls <code>audit_dom</code> to capture the real page DOM.
                    This reveals the <strong>actual</strong> CSS classes, data attributes, and DOM hierarchy —
                    which almost always differs from the initial skeleton's assumptions.
                  </p>
                  <h4>Key Discoveries from Intune Example</h4>
                  <ul>
                    <li>Sidebar uses <code>a.fxs-sidebar-item-link[aria-label]</code>, not <code>.ant-menu-item</code></li>
                    <li>Blade submenu's <code>data-itemid</code> is on <code>div.fxc-menu-favoriteicon</code>, <strong>not on <code>li</code></strong></li>
                    <li>Correct selector: <code>li:has(div[data-itemid='xxx']) &gt; a.fxc-menu-item</code></li>
                    <li>Submenu items may be <code>visible=false</code>, requiring <code>scroll_into_view</code> + <code>force click</code></li>
                  </ul>
                  <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                    <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#fa8c16' }} />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>Without DOM Audit, All Locators Are Guesses</div>
                      <div style={{ lineHeight: 1.8 }}>
                        Phase 2 is the most critical step. Skipping it means all selectors in the executor are theoretical
                        and will fail at runtime. Always audit before you code.
                      </div>
                    </div>
                  </div>
                </div>
              </Collapsible>

              {/* ── Phase 3 Detail ── */}
              <Collapsible title="Phase 3: Run &amp; Fix → Expose Bugs (Iterative)">
                <div className={styles.infoBox}>
                  <h4>What Happens</h4>
                  <p>
                    Run the actual test case and monitor MCP Server logs. Each failure reveals a bug in the executor.
                    Fix it, re-run, and repeat until the case passes. This phase typically loops <strong>5-8 rounds</strong>.
                  </p>
                  <h4>Typical Bug Categories (from Intune Experience)</h4>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr><th>Bug</th><th>Root Cause</th><th>Fix</th></tr>
                    </thead>
                    <tbody>
                      <tr><td>Wrong executor called</td><td>structured_intent_executor routes to generic page_executor instead of project-specific one</td><td>Add dynamic project detection via URL</td></tr>
                      <tr><td><code>unexpected indent</code></td><td>sample_code indentation inconsistency in template</td><td>Unify indentation, verify with decode_test.py</td></tr>
                      <tr><td><code>name 'true' is not defined</code></td><td>JSON string missing quotes in template</td><td>Wrap <code>__INTENT_JSON__</code> in single quotes</td></tr>
                      <tr><td>Menu item not found</td><td>data-itemid on wrong DOM element</td><td>Fix selector to target correct element</td></tr>
                      <tr><td>Element not visible</td><td>Virtual scroll / skeleton screen overlay</td><td>Wait for skeleton hidden + scroll_into_view</td></tr>
                      <tr><td>Card selection not recognized</td><td>Radio locator doesn't support card-style UI</td><td>Add <code>div[role='button']</code> / <code>fui-Card</code> support</td></tr>
                    </tbody>
                  </table>
                  <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                    <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>Monitoring Rule: Check Full Log, Not Just Last Step</div>
                      <div style={{ lineHeight: 1.8 }}>
                        When debugging, always review the <strong>entire case log</strong> (Step 1 through Step N),
                        not just the failed step. Many failures are caused by incorrect state from a previous step.
                        Filter by <code>runGuid</code> to see all steps for a single case.
                      </div>
                    </div>
                  </div>
                </div>
              </Collapsible>

              {/* ── Phase 4 Detail ── */}
              <Collapsible title="Phase 4: Step Derivation → Translate NL to Locators">
                <div className={styles.infoBox}>
                  <h4>What Happens</h4>
                  <p>
                    User provides typical operation steps (e.g., "Navigate to Devices → Windows → Configuration profiles").
                    AI combines DOM audit results with Playwright expertise to derive <strong>for each step</strong>:
                    the intent structure, executor route, and DOM locator strategy.
                  </p>
                  <h4>Example: Intune 13-Step Derivation</h4>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr><th>Step</th><th>NL Description</th><th>Intent</th><th>Executor</th><th>Key Locator</th></tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>1</td>
                        <td>Navigate to Devices → Windows → Configuration profiles</td>
                        <td><code>action=navigate, menu_path="Devices,Windows,Configuration profiles"</code></td>
                        <td>pageexecutor</td>
                        <td>sidebar: <code>fxs-sidebar-item-link</code>, blade: <code>div[data-itemid]</code></td>
                      </tr>
                      <tr>
                        <td>2</td>
                        <td>Click Create profile</td>
                        <td><code>action=click, type=button, label="Create"</code></td>
                        <td>pageexecutor</td>
                        <td><code>get_by_role('button', name='Create')</code></td>
                      </tr>
                      <tr>
                        <td>3</td>
                        <td>Select Platform = Windows 10 and later</td>
                        <td><code>action=select, type=dropdown, label="Platform"</code></td>
                        <td>formexecutor</td>
                        <td><code>.ms-Dropdown → .ms-ContextualMenu-item</code></td>
                      </tr>
                      <tr>
                        <td>4</td>
                        <td>Select Templates → Email</td>
                        <td><code>action=select, type=card/template</code></td>
                        <td>formexecutor</td>
                        <td><code>div[role='button']:has-text('Templates')</code></td>
                      </tr>
                      <tr>
                        <td>6</td>
                        <td>Enter Name = email_RA</td>
                        <td><code>action=fill, type=input, label="Name"</code></td>
                        <td>formexecutor</td>
                        <td><code>.ms-TextField label → input.ms-TextField-field</code></td>
                      </tr>
                      <tr>
                        <td>12</td>
                        <td>Assign RA group</td>
                        <td><code>action=click, type=button, label="Add groups"</code></td>
                        <td>formexecutor</td>
                        <td><code>button:has-text('Add groups')</code></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </Collapsible>

              {/* ── Phase 5 Detail ── */}
              <Collapsible title="Phase 5: Pattern Generalization → From Steps to Patterns">
                <div className={styles.infoBox}>
                  <h4>What Happens</h4>
                  <p>
                    From the step-by-step derivation, extract <strong>common operation patterns</strong> that apply to
                    <em> any</em> case, not just the specific 13-step example. This is the key insight:
                    <strong> enumerate patterns, not cases</strong>.
                  </p>
                  <h4>7 Operation Patterns (from Intune)</h4>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr><th>ID</th><th>Pattern</th><th>Trigger</th><th>Executor</th></tr>
                    </thead>
                    <tbody>
                      <tr><td>P1</td><td>Multi-level navigation</td><td>"Navigate to X → Y → Z"</td><td>pageexecutor</td></tr>
                      <tr><td>P2</td><td>Command bar button click</td><td>"Click Create / Add / Delete"</td><td>pageexecutor</td></tr>
                      <tr><td>P3</td><td>Wizard entry selection</td><td>"Select Platform / Template / Card"</td><td>formexecutor</td></tr>
                      <tr><td>P4</td><td>Form fill</td><td>"Enter X in Y" / "Set X = Y"</td><td>formexecutor</td></tr>
                      <tr><td>P5</td><td>Wizard step navigation</td><td>"Click Next / Review + Create"</td><td>formexecutor</td></tr>
                      <tr><td>P6</td><td>Assignment operation</td><td>"Assign X group"</td><td>formexecutor</td></tr>
                      <tr><td>P7</td><td>Final submit</td><td>"Click Create / Save / Submit"</td><td>pageexecutor</td></tr>
                    </tbody>
                  </table>
                  <h4>What Goes into YAML Knowledge Base</h4>
                  <ul>
                    <li><strong>sidebar_items:</strong> Menu name → aria-label mapping</li>
                    <li><strong>blade_submenu_items:</strong> Submenu name → data-itemid mapping (critical for navigation)</li>
                    <li><strong>operation_patterns:</strong> P1-P7 with trigger → intent template → locator strategy</li>
                    <li><strong>nl_to_intent_rules:</strong> NL keyword → pattern routing</li>
                    <li><strong>wizard_flows:</strong> Typical wizard step definitions</li>
                    <li><strong>pitfalls:</strong> Common traps and how to avoid them</li>
                    <li><strong>locator_priority:</strong> DOM locator fallback chain</li>
                  </ul>
                  <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                    <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#52c41a' }} />
                    <div className={styles.insightContent}>
                      <div className={styles.insightTitle}>Why Patterns, Not Cases?</div>
                      <div style={{ lineHeight: 1.8 }}>
                        A project may have 200+ test cases. Enumerating each case's steps in YAML is unsustainable.
                        With 7 operation patterns, the LLM can derive the correct intent for <strong>any</strong> case
                        by matching NL keywords to patterns. New cases require zero YAML changes.
                      </div>
                    </div>
                  </div>
                </div>
              </Collapsible>

              {/* ── Quick Reference: File Checklist ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-clipboard-list" style={{ marginRight: 6, color: '#13c2c2' }} />Quick Reference: New Project File Checklist</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>#</th><th>File</th><th>One-Line Purpose</th><th>Template Source</th></tr>
                  </thead>
                  <tbody>
                    <tr><td>1</td><td><code>config/scan_profiles/{'{p}'}.yaml</code></td><td>Scan config + operation knowledge (most important)</td><td>Copy <code>intune.yaml</code></td></tr>
                    <tr><td>2</td><td><code>src/mcp_server/{'{p}'}_tools.py</code></td><td>MCP tool registration entry</td><td>Copy <code>intune_tools.py</code></td></tr>
                    <tr><td>3</td><td><code>src/mcp_server/{'{p}'}_business_tools.py</code></td><td>Business API tools (can be empty)</td><td>Copy <code>intune_business_tools.py</code></td></tr>
                    <tr><td>4</td><td><code>src/mcp_server/{'{p}'}_pageexecutor.py</code></td><td>Page-level executor (navigation, clicks)</td><td>Copy <code>intune_pageexecutor.py</code></td></tr>
                    <tr><td>5</td><td><code>src/mcp_server/{'{p}'}_formexecutor.py</code></td><td>Form-level executor (fill, select, toggle)</td><td>Copy <code>intune_formexecutor.py</code></td></tr>
                    <tr><td>6</td><td><code>src/mcp_server/{'{p}'}_tableexecutor.py</code></td><td>Table-level executor (row click, verify)</td><td>Copy <code>intune_tableexecutor.py</code></td></tr>
                    <tr><td>7</td><td><code>src/playwright_server/project_handlers/{'{p}'}_handler.py</code></td><td>Site adapter (popup, noise, language)</td><td>Copy <code>intune_handler.py</code></td></tr>
                    <tr><td>8</td><td><code>src/playwright_server/login/{'{p}'}_login.py</code></td><td>Login strategy</td><td>Copy <code>intune_login.py</code></td></tr>
                    <tr><td>9</td><td><code>main.py</code> <span style={{ color: '#999' }}>(modify)</span></td><td>Add import + Mount 2 routes</td><td>—</td></tr>
                    <tr><td>10</td><td><code>config_loader.py</code> <span style={{ color: '#999' }}>(modify)</span></td><td>Add URL pattern mapping</td><td>—</td></tr>
                    <tr><td>11</td><td><code>nl_tools_registry.py</code> <span style={{ color: '#999' }}>(modify)</span></td><td>Add project branch in executor routing</td><td>—</td></tr>
                    <tr><td>12</td><td><code>handlers/__init__.py</code> <span style={{ color: '#999' }}>(modify)</span></td><td>Register site adapter</td><td>—</td></tr>
                    <tr><td>13</td><td><code>login/__init__.py</code> <span style={{ color: '#999' }}>(modify)</span></td><td>Register login strategy</td><td>—</td></tr>
                  </tbody>
                </table>
              </div>

              {/* ── The Prompt Template ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-magic" style={{ marginRight: 6, color: '#eb2f96' }} />The Prompt Template</h4>
                <p>When onboarding a new project, use this prompt to drive the 5-phase process:</p>
                <div style={{ background: '#1a1a2e', color: '#e0e0e0', padding: 16, borderRadius: 8, fontFamily: 'monospace', fontSize: 12, lineHeight: 1.8, whiteSpace: 'pre-wrap' }}>
{`I'm onboarding a new project {PROJECT_NAME}, URL: {URL}, frontend: {FRAMEWORK}, login: {LOGIN_METHOD}.

Follow the 5-phase methodology:

【Phase 1】I'll give you existing tool code → you produce yaml + executor initial skeleton
【Phase 2】I'll start a case → you audit DOM, calibrate selectors
【Phase 3】You run case, check logs, fix bugs → loop until case passes
【Phase 4】I'll give you typical operation steps → you derive intent + locator for each step
【Phase 5】You generalize step derivations into operation patterns, save to yaml knowledge base

Starting Phase 1 now. Existing tool code:
{paste code here}`}
                </div>
              </div>
            </div>

            <div className={styles.guideFooter}>
              Tool Refactoring Principles — From 41 to 34 to 1+3 &middot; Three-Layer Architecture &middot; Alias Mapping &middot; New Project 5-Phase Onboarding &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 5: Scan & Locator Config — Config-Driven DOM Audit
       *  How YAML profiles replace hardcoded scan/locator logic
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'scan-locator-config' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-file-alt" /> Config-Driven Architecture
              </div>
              <h1>Scan &amp; Locator<br />Configuration Guide</h1>
              <p className={styles.heroDesc}>
                Replace hardcoded DOM scan selectors and element locator strategies with YAML
                configuration files. Today a button, tomorrow a span — change the YAML, not the code.
                Supports project-level overrides (flow.yaml, oneforma.yaml) with deep-merge semantics.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-06-21</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> 1 PO · 2 BA · 2 Architects · Playwright Experts</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-cube" /> P1~P6 Phases Implemented</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-vial" /> 142 Unit Tests Passing</span>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-wrench" /> AutoHealer Self-Healing</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>

            {/* Cross-reference to EvolveGuide for Scan Engine overview */}
            <div style={{ background: '#e6f4ff', border: '1px solid #91caff', borderRadius: 8, padding: '10px 16px', marginBottom: 16, display: 'flex', alignItems: 'center', gap: 10 }}>
              <i className="fas fa-info-circle" style={{ color: '#1890ff', fontSize: 16 }} />
              <span style={{ fontSize: 13, color: '#555' }}>
                <strong>See also:</strong> The <a href="/evolve-guide" style={{ color: '#1890ff', textDecoration: 'underline' }}>Evolution Guide → Scan Engine</a> tab has the high-level scan engine architecture and evolution story.
              </span>
            </div>

            {/* ═══ Section 0: Why Config-Driven? The Problem ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-fire" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Problem: Hardcoded Scans &amp; Locators</div>
                  <div className={styles.sectionSubtitle}>
                    Why "Labels display switch" icon couldn't be found — and why fixing it in code was unsustainable
                  </div>
                </div>
              </div>

              {/* ── PO Perspective ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#fa541c' }}>
                  <i className="fas fa-bullhorn" style={{ marginRight: 6 }} />
                  PO View — Business Pain
                </h4>
                <p>
                  <strong>Scenario:</strong> A Flow document page has a custom icon button "Labels display switch"
                  (next to the Search button). It's a <code>&lt;button&gt;</code> with no text, only a
                  background-image. The original <code>audit_dom</code> only scanned <code>button, a, [role="button"]</code>
                  and required text content — so this icon was invisible to the system.
                </p>
                <p>
                  <strong>Root cause:</strong> Scan selectors and locator strategies were hardcoded in
                  <code> playwright_tools.py</code> and <code>page_executor.py</code>. Every new UI pattern required
                  a code change, a redeploy, and a prayer that nothing else broke.
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th style={{ width: '25%' }}>Pain Point</th><th style={{ width: '37%' }}>Before (Hardcoded)</th><th style={{ width: '38%' }}>After (Config-Driven)</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>New icon type</strong></td>
                      <td>Edit Python code → restart MCP Server → test</td>
                      <td>Add 2 lines to <code>flow.yaml</code> → auto hot-reload</td>
                    </tr>
                    <tr>
                      <td><strong>Project-specific UI</strong></td>
                      <td><code>if project == 'flow'</code> branches everywhere</td>
                      <td>Separate <code>flow.yaml</code> / <code>oneforma.yaml</code> profiles</td>
                    </tr>
                    <tr>
                      <td><strong>Locator strategy tuning</strong></td>
                      <td>Modify <code>_locate_page_icon</code> pass 1~7 in code</td>
                      <td>Reorder <code>icon_strategies</code> array in YAML</td>
                    </tr>
                    <tr>
                      <td><strong>Rollback a bad change</strong></td>
                      <td>Git revert → redeploy → restart</td>
                      <td>Restore previous YAML file (seconds)</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── BA 1 Perspective: User Journey ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#1890ff' }}>
                  <i className="fas fa-route" style={{ marginRight: 6 }} />
                  BA View — User Journey: Finding an Icon
                </h4>
                <p><strong>The journey of locating "Labels display switch" icon:</strong></p>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>Step 1</strong><br />audit_dom scans page<br /><small>Reads scan_profiles/default.yaml</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <strong>Step 2</strong><br />toolbar_icons category<br /><small>Captures all [class*='icon'], [aria-label], [title]</small>
                    </div>
                  </div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>Step 3</strong><br />LocatorEngine runs strategies<br /><small>Reads locator_profiles/default.yaml</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <strong>Step 4</strong><br />toolbar_sibling_scan strategy<br /><small>Finds Search button → scans siblings → matches "switch"</small>
                    </div>
                  </div>
                </div>
                <p style={{ marginTop: 12 }}>
                  <strong>Key insight:</strong> The entire flow is driven by YAML config. If the icon moves or
                  changes class, you update the YAML — not the Python code.
                </p>
              </div>

              {/* ── BA 2 Perspective: Acceptance Criteria ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#52c41a' }}>
                  <i className="fas fa-check-circle" style={{ marginRight: 6 }} />
                  BA View — Acceptance Criteria
                </h4>
                <div className={styles.checklist}>
                  <div className={styles.checkItem}>
                    <span className={`${styles.checkIcon} ${styles.checkPass}`}><i className="fas fa-check" /></span>
                    <span>Non-standard icons (svg, i, span with icon class) are scanned by <code>audit_dom</code></span>
                  </div>
                  <div className={styles.checkItem}>
                    <span className={`${styles.checkIcon} ${styles.checkPass}`}><i className="fas fa-check" /></span>
                    <span>Icon locator supports tooltip, aria-label, class, and sibling-scan strategies</span>
                  </div>
                  <div className={styles.checkItem}>
                    <span className={`${styles.checkIcon} ${styles.checkPass}`}><i className="fas fa-check" /></span>
                    <span>Project-specific profiles (<code>flow.yaml</code>, <code>oneforma.yaml</code>) merge with default</span>
                  </div>
                  <div className={styles.checkItem}>
                    <span className={`${styles.checkIcon} ${styles.checkPass}`}><i className="fas fa-check" /></span>
                    <span>YAML changes hot-reload via mtime detection — no MCP restart needed</span>
                  </div>
                  <div className={styles.checkItem}>
                    <span className={`${styles.checkIcon} ${styles.checkPass}`}><i className="fas fa-check" /></span>
                    <span>Inline JS fallback preserved when <code>SCAN_ENGINE_ENABLED=0</code> (backward compat)</span>
                  </div>
                  <div className={styles.checkItem}>
                    <span className={`${styles.checkIcon} ${styles.checkPass}`}><i className="fas fa-check" /></span>
                    <span>JS safety validation blocks <code>eval()</code>, <code>fetch()</code>, <code>localStorage</code> in custom_filter</span>
                  </div>
                </div>
              </div>
            </div>

            {/* ═══ Section 1: Architecture Overview ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architecture: 3 Engines + 2 Profile Types</div>
                  <div className={styles.sectionSubtitle}>
                    config_loader → scan_engine → locator_engine, driven by scan_profiles &amp; locator_profiles
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-layer-group" style={{ marginRight: 6, color: '#722ed1' }} />Three-Layer Architecture</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Layer</th><th>File</th><th>Responsibility</th><th>Input → Output</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1. Config Loader</strong></td>
                      <td><code>config_loader.py</code></td>
                      <td>Load YAML, detect project from URL, deep-merge profiles, mtime cache</td>
                      <td>project name → merged dict</td>
                    </tr>
                    <tr>
                      <td><strong>2. Scan Engine</strong></td>
                      <td><code>scan_engine.py</code></td>
                      <td>Generate JavaScript from YAML categories, validate JS safety</td>
                      <td>scan_profile dict → JS string</td>
                    </tr>
                    <tr>
                      <td><strong>3. Locator Engine</strong></td>
                      <td><code>locator_engine.py</code></td>
                      <td>Execute locator strategies in order, first match wins</td>
                      <td>locator_profile dict + page → Playwright Locator</td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 20 }}><i className="fas fa-folder-tree" style={{ marginRight: 6, color: '#13c2c2' }} />File Structure</h4>
                <pre className={styles.codeBlock}><code>{`config/
├── schema/
│   └── v1.schema.json          # JSON Schema for validation
├── scan_profiles/               # DOM scan categories (what to scan)
│   ├── default.yaml            # Base profile (buttons, inputs, toolbar_icons, ...)
│   ├── flow.yaml               # Flow-specific overrides (extends default)
│   └── oneforma.yaml           # OneForma-specific overrides
└── locator_profiles/            # Element locator strategies (how to find)
    ├── default.yaml            # Base strategies (class_based, sibling_scan, iframe, ...)
    ├── flow.yaml               # Flow-specific strategies (document_header_switch)
    └── oneforma.yaml           # OneForma-specific strategies (el-icon)`}</code></pre>

                <h4 style={{ marginTop: 20 }}><i className="fas fa-link" style={{ marginRight: 6, color: '#fa8c16' }} />Data Flow</h4>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>page.url</strong><br /><small>e.g. flow-qa.centific.com</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <strong>detect_project()</strong><br /><small>URL → "flow" / "oneforma" / "default"</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>get_scan_profile("flow")</strong><br /><small>default.yaml + flow.yaml merged</small>
                    </div>
                  </div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <strong>ScanEngine.generate_scan_js()</strong><br /><small>YAML categories → JavaScript</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>page.evaluate(js)</strong><br /><small>Run scan in browser</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <strong>JSON result</strong><br /><small>buttons, toolbar_icons, iframes, ...</small>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* ═══ Section 2: scan_profiles — What to Scan ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-search" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>scan_profiles/*.yaml — DOM Scan Categories</div>
                  <div className={styles.sectionSubtitle}>
                    Define what elements to capture during audit_dom. Each category = one selector list + fields + filters.
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-code" style={{ marginRight: 6, color: '#1890ff' }} />Anatomy of a Scan Category</h4>
                <pre className={styles.codeBlock}><code>{`# config/scan_profiles/default.yaml (excerpt)
categories:
  toolbar_icons:                    # ← Category name (becomes r.toolbar_icons in JS)
    description: "Non-standard icon elements"
    selectors:                       # ← CSS selectors to query (OR logic)
      - "[class*='icon']"
      - "[aria-label]"
      - "[title]"
      - "[data-tooltip]"
      - "svg[class]"
    filters:                         # ← Optional filters
      deduplicate: true              #   Remove duplicate elements
      clickable_only: true           #   Only keep clickable elements
      clickable_check:               #   How to determine "clickable"
        - "el.onclick !== null"
        - "style.cursor === 'pointer'"
        - "el.getAttribute('role') === 'button'"
    fields:                          # ← What attributes to extract
      - { name: tag, expr: "el.tagName.toLowerCase()" }
      - { name: aria_label, attr: "aria-label", max_length: 50 }
      - { name: tooltip, expr: "el.getAttribute('data-tooltip')||''" }
      - { name: class, expr: "el.className", max_length: 100 }
      - { name: visible, expr: "isVisible(el)" }`}</code></pre>

                <table className={styles.guideTable} style={{ marginTop: 12 }}>
                  <thead>
                    <tr><th>Field Type</th><th>YAML Key</th><th>Description</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Attribute</strong></td>
                      <td><code>attr</code></td>
                      <td>Read element attribute</td>
                      <td><code>attr: "aria-label"</code></td>
                    </tr>
                    <tr>
                      <td><strong>Expression</strong></td>
                      <td><code>expr</code></td>
                      <td>JS expression (el is the element)</td>
                      <td><code>expr: "el.tagName.toLowerCase()"</code></td>
                    </tr>
                    <tr>
                      <td><strong>Max length</strong></td>
                      <td><code>max_length</code></td>
                      <td>Truncate value to N chars</td>
                      <td><code>max_length: 50</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-list-ul" style={{ marginRight: 6, color: '#52c41a' }} />Built-in Category Types</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Type</th><th>YAML Key</th><th>Use Case</th><th>Example Category</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Standard</strong></td>
                      <td><em>(default)</em></td>
                      <td>Query selectors, extract fields</td>
                      <td><code>buttons</code>, <code>inputs</code>, <code>toolbar_icons</code></td>
                    </tr>
                    <tr>
                      <td><strong>Row Scan</strong></td>
                      <td><code>is_row_scan: true</code></td>
                      <td>Scan table rows, extract per-row actions</td>
                      <td><code>table_actions</code></td>
                    </tr>
                    <tr>
                      <td><strong>Anchor Scan</strong></td>
                      <td><code>is_anchor_scan: true</code></td>
                      <td>Find anchor element, scan its parent/siblings</td>
                      <td><code>search_button_area</code></td>
                    </tr>
                    <tr>
                      <td><strong>iframe Scan</strong></td>
                      <td><code>is_iframe_scan: true</code></td>
                      <td>Scan inside iframes (handles cross-origin)</td>
                      <td><code>iframes</code></td>
                    </tr>
                    <tr>
                      <td><strong>Static Counts</strong></td>
                      <td><code>static_counts: {'{...}'}</code></td>
                      <td>Count elements matching selectors (no extraction)</td>
                      <td><code>selector_counts</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ═══ Section 3: locator_profiles — How to Find ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-crosshairs" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>locator_profiles/*.yaml — Element Locator Strategies</div>
                  <div className={styles.sectionSubtitle}>
                    Define ordered strategies to locate elements. First match wins. Strategies are composable &amp; reorderable.
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-code" style={{ marginRight: 6, color: '#722ed1' }} />Anatomy of a Locator Strategy</h4>
                <pre className={styles.codeBlock}><code>{`# config/locator_profiles/default.yaml (excerpt)
icon_strategies:                     # ← Ordered list, first match wins
  - name: "class_based_match"        # ← Strategy name (for logging)
    description: "Match by class attribute"
    condition: "icon_name or target_text"  # ← When to run (Python eval)
    keywords_from: "target_text"      # ← Extract keywords from this field
    keyword_filter: "len(word) >= 4 and word != 'display'"
    selectors:                        # ← XPath selectors with placeholders
      - "//*[contains(translate(@class,'ABC...','abc...'),'{keyword}')]"
    tag_priority: ["button", "svg", "i", "span", "div", "a"]
    require_cursor_pointer: true      # ← Only match elements with cursor:pointer
    require_visible: true
    timeout_ms: 500
    max_candidates: 10

  - name: "toolbar_sibling_scan"      # ← Another strategy
    description: "Find search button, scan siblings"
    condition: "icon_name or target_text"
    anchor_selector: "button:has-text('Search'), [class*='search']"
    scan_relative: "parent"
    match_fields: ["tooltip", "aria-label", "title", "text", "class"]
    match_text: "{target_text}"
    case_insensitive: true
    require_cursor_pointer: true`}</code></pre>

                <h4 style={{ marginTop: 16 }}><i className="fas fa-magic" style={{ marginRight: 6, color: '#fa8c16' }} />Placeholder Substitution</h4>
                <p>Selectors support these placeholders (replaced at runtime):</p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Placeholder</th><th>Replaced With</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>{'{icon}'}</code></td>
                      <td>Original icon name</td>
                      <td><code>button:has-text('{'{icon}' }')</code> → <code>button:has-text('Save')</code></td>
                    </tr>
                    <tr>
                      <td><code>{'{icon_lower}'}</code></td>
                      <td>Lowercase icon name</td>
                      <td><code>.anticon-{'{icon_lower}'}</code> → <code>.anticon-plus</code></td>
                    </tr>
                    <tr>
                      <td><code>{'{target_text}'}</code></td>
                      <td>Target text parameter</td>
                      <td><code>[title='{'{target_text}' }']</code> → <code>[title='Save Changes']</code></td>
                    </tr>
                    <tr>
                      <td><code>{'{keyword}'}</code></td>
                      <td>Extracted keyword (from keywords_from)</td>
                      <td><code>[class*='{'{keyword}' }']</code> → <code>[class*='switch']</code></td>
                    </tr>
                    <tr>
                      <td><code>{'{text}'}</code></td>
                      <td>target_text or icon_name (fallback)</td>
                      <td>Used when target_text is optional</td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}><i className="fas fa-filter" style={{ marginRight: 6, color: '#13c2c2' }} />Condition Expressions</h4>
                <p>The <code>condition</code> field is a Python expression evaluated with <code>icon_name</code> and <code>target_text</code> in scope:</p>
                <pre className={styles.codeBlock}><code>{`# Run only when target_text is provided
condition: "target_text is not None"

# Run only for specific icon names
condition: "icon_name in ('ellipsis', 'more', 'three-dots')"

# Run for long names or multi-word names
condition: "len(icon_name) > 8 or ' ' in icon_name"

# Always run (or omit condition)
condition: "icon_name or target_text"`}</code></pre>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-list-ol" style={{ marginRight: 6, color: '#1890ff' }} />Strategy Types &amp; Dispatch</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Strategy Type</th><th>Trigger Key</th><th>Behavior</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Class-Based</strong></td>
                      <td><code>keywords_from</code></td>
                      <td>Extract keywords, match class attribute</td>
                      <td>Find "switch" in class names</td>
                    </tr>
                    <tr>
                      <td><strong>Sibling Scan</strong></td>
                      <td><code>anchor_selector</code></td>
                      <td>Find anchor, scan siblings for match</td>
                      <td>Find Search button → scan siblings</td>
                    </tr>
                    <tr>
                      <td><strong>iframe Search</strong></td>
                      <td><code>scan_frames</code></td>
                      <td>Search inside all iframes</td>
                      <td>Find icon inside blob iframe</td>
                    </tr>
                    <tr>
                      <td><strong>Selector-Based</strong></td>
                      <td><em>(default)</em></td>
                      <td>Try selectors with placeholder rendering</td>
                      <td><code>button:has-text('{'{icon}'}')</code></td>
                    </tr>
                    <tr>
                      <td><strong>Ellipsis Fallback</strong></td>
                      <td>name contains "ellipsis"</td>
                      <td>Last-resort: find three-dots menu</td>
                      <td>Overflow menu button</td>
                    </tr>
                    <tr style={{ background: '#f6ffed' }}>
                      <td><strong>Hover Scan <span className={styles.tag} style={{ background: '#52c41a', color: '#fff', fontSize: 10, marginLeft: 4 }}>P6 NEW</span></strong></td>
                      <td><code>strategy_type: hover_scan</code></td>
                      <td>Hover each candidate button, check tooltip text for match</td>
                      <td>Find ctf-trigger icon via tooltip "Labels display switch"</td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}><i className="fas fa-mouse-pointer" style={{ marginRight: 6, color: '#eb2f96' }} />Hover Scan Strategy (P6)</h4>
                <p>
                  The <code>hover_scan</code> strategy type is the ultimate fallback for icon-only buttons
                  that have <strong>no text, no aria-label, no title</strong> — only a tooltip that appears on hover.
                  This is common in Ant Design icon buttons (<code>button.ant-btn-icon-only</code>).
                </p>
                <pre className={styles.codeBlock}><code>{`# Strategy type: hover_scan
- name: "hover_tooltip_scan"
  condition: "target_text"
  strategy_type: "hover_scan"            # ← triggers _exec_hover_scan()
  scan_selectors:                       # ← buttons to hover
    - "button.ant-btn-icon-only"
    - ".ant-btn-icon-only"
  tooltip_selectors:                    # ← where tooltip text appears
    - ".ant-tooltip-inner"
    - "[role='tooltip']"
  hover_delay_ms: 800                   # ← wait for tooltip to show
  match_text: "{target_text}"           # ← text to match (case-insensitive)
  case_insensitive: true
  timeout_ms: 3000`}</code></pre>
                <p style={{ marginTop: 8 }}>
                  <strong>Execution flow:</strong> For each candidate button → <code>hover()</code> → wait 800ms →
                  check tooltip text → if matches, return element → move mouse to (0,0) to close tooltip.
                </p>
              </div>
            </div>

            {/* ═══ Section 4: Project Profiles — flow.yaml & oneforma.yaml ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-project-diagram" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Project Profiles: flow.yaml &amp; oneforma.yaml</div>
                  <div className={styles.sectionSubtitle}>
                    How to extend default profiles for project-specific UI patterns
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-git-merge" style={{ marginRight: 6, color: '#fa541c' }} />Deep-Merge Semantics</h4>
                <p>Project profiles use <code>extends: default</code> and are deep-merged with the base profile:</p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Data Type</th><th>Merge Behavior</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Dict (categories)</strong></td>
                      <td>Key-by-key merge, project wins on conflict</td>
                      <td>default.buttons + flow.flow_document_icons = both present</td>
                    </tr>
                    <tr>
                      <td><strong>List (strategies)</strong></td>
                      <td>Concatenation (project strategies appended after default)</td>
                      <td>5 default strategies + 1 flow strategy = 6 total</td>
                    </tr>
                    <tr>
                      <td><strong>Scalar</strong></td>
                      <td>Project value overrides default</td>
                      <td><code>profile_name: flow</code> overrides <code>default</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── flow.yaml Example ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-file-code" style={{ marginRight: 6, color: '#1890ff' }} />Example: flow.yaml (Scan Profile)</h4>
                <p>Flow has custom document header icons that don't exist in OneForma. Add a new category:</p>
                <pre className={styles.codeBlock}><code>{`# config/scan_profiles/flow.yaml
version: 1
profile_name: flow
extends: default              # ← Merge with default.yaml

categories:
  # Flow-specific: document header icons (custom buttons)
  flow_document_icons:       # ← New category, added to existing categories
    description: "Flow document header custom icon buttons"
    selectors:
      - "button.document-header-switch"
      - "button[class*='document-header']"
      - "svg.document-header-switch-icon"
      - ".document-header-action"
    filters:
      max_count: 20
    fields:
      - { name: tag, expr: "el.tagName.toLowerCase()" }
      - { name: class, expr: "el.className", max_length: 100 }
      - { name: aria_label, attr: "aria-label", max_length: 50 }
      - { name: title, attr: "title", max_length: 50 }
      - { name: visible, expr: "isVisible(el)" }
      - { name: cursor, expr: "window.getComputedStyle(el).cursor" }
      - { name: outer_html, expr: "el.outerHTML", max_length: 200 }`}</code></pre>
                <p style={{ marginTop: 8 }}>
                  <strong>Result:</strong> When <code>detect_project()</code> returns <code>"flow"</code>,
                  <code>get_scan_profile("flow")</code> returns a merged dict with all default categories
                  <em>plus</em> <code>flow_document_icons</code>.
                </p>
              </div>

              {/* ── flow.yaml Locator Example ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-file-code" style={{ marginRight: 6, color: '#722ed1' }} />Example: flow.yaml (Locator Profile)</h4>
                <p>Add Flow-specific icon locator strategies (appended after default strategies):</p>
                <pre className={styles.codeBlock}><code>{`# config/locator_profiles/flow.yaml
version: 1
profile_name: flow
extends: default

# Appended to default icon_strategies (runs AFTER default strategies)
icon_strategies:
  # ── Strategy 1: ctf-trigger icon (CodeTrigger Framework) ──
  # Fixes "Labels display switch" button mis-click.
  # Root cause: original selector "document-header-switch" was wrong;
  # actual class is "ctf-trigger" with svg.ctf-config-icon inside.
  - name: "flow_document_header_switch"
    description: "Flow ctf-trigger icon — CodeTrigger Framework configuration trigger"
    condition: "target_text and 'switch' in target_text.lower()"
    selectors:
      - "button.ctf-trigger.ant-btn-icon-only"     # precise class match
      - "button.ctf-trigger"                         # loose class match
      - "button:has(svg.ctf-config-icon)"            # SVG class match
    require_visible: true
    timeout_ms: 500
    priority: 60

  # ── Strategy 2: hover-scan for icon-only buttons without text ──
  # Ultimate fallback: hover each icon-only button, check tooltip text.
  # Used when button has no aria-label, no title, no text — only tooltip on hover.
  - name: "flow_hover_tooltip_scan"
    description: "Hover all icon-only buttons, check tooltip text for match"
    condition: "target_text"
    strategy_type: "hover_scan"
    scan_selectors:
      - "button.ant-btn-icon-only"
      - ".ant-btn-icon-only"
    tooltip_selectors:
      - ".ant-tooltip-inner"
      - "[role='tooltip']"
    hover_delay_ms: 800
    match_text: "{target_text}"
    case_insensitive: true
    require_visible: true
    timeout_ms: 3000
    priority: 55`}</code></pre>
                <p style={{ marginTop: 8 }}>
                  <strong>Strategy order:</strong> Default strategies run first (class_based_match, sibling_scan, iframe_search).
                  If none match, <code>flow_document_header_switch</code> tries the <code>ctf-trigger</code> class.
                  If that also fails, <code>flow_hover_tooltip_scan</code> hovers every icon-only button and matches tooltip text.
                </p>
                <div className={styles.insightBox + ' ' + styles.insightBoxWarn} style={{ marginTop: 8 }}>
                  <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>P6 Fix: ctf-trigger vs document-header-switch</div>
                    The original <code>flow.yaml</code> used <code>button.document-header-switch</code> as selector,
                    but the actual button class is <code>ctf-trigger</code> (CodeTrigger Framework). The mis-click
                    happened because the wrong button (<code>document-header-panel-toggle</code>) was matched by
                    sibling scan. Fixed by adding precise <code>ctf-trigger</code> selectors + hover_scan fallback.
                  </div>
                </div>
              </div>

              {/* ── oneforma.yaml Example ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-file-code" style={{ marginRight: 6, color: '#52c41a' }} />Example: oneforma.yaml (Locator Profile)</h4>
                <p>OneForma uses Element UI (<code>.el-icon-*</code> classes). Add a strategy for Element UI icons:</p>
                <pre className={styles.codeBlock}><code>{`# config/locator_profiles/oneforma.yaml
version: 1
profile_name: oneforma
extends: default

icon_strategies:
  - name: "oneforma_el_icon"
    description: "OneForma Element UI icon — el-icon class based"
    condition: "icon_name"
    selectors:
      - "i[class*='el-icon-{icon_lower}']"
      - ".el-icon-{icon_lower}"
    require_visible: true
    timeout_ms: 1000
    return_ancestor: "button[1] | a[1] | *[@role='button'][1]"`}</code></pre>
                <p style={{ marginTop: 8 }}>
                  <strong>Note:</strong> <code>{'{icon_lower}'}</code> is replaced with the lowercase icon name
                  (e.g., <code>edit</code> → <code>.el-icon-edit</code>).
                </p>
              </div>

              {/* ── How to Add a New Project ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-plus-circle" style={{ marginRight: 6, color: '#13c2c2' }} />How to Add a New Project</h4>
                <p><strong>Scenario:</strong> You want to add support for a new project "powerautomate".</p>
                <ol style={{ paddingLeft: 20, lineHeight: 1.8 }}>
                  <li>
                    <strong>Register URL pattern</strong> in <code>config_loader.py</code>:
                    <pre className={styles.codeBlock}><code>{`_PROJECT_URL_PATTERNS = {
    "oneforma": [r"oneforma\\.com", r"stg-web\\.oneforma"],
    "flow": [r"flow-qa\\.centific\\.com", r"flow\\.centific\\.com"],
    "powerautomate": [r"make\\.powerautomate\\.com"],  # ← NEW
}`}</code></pre>
                  </li>
                  <li>
                    <strong>Create scan profile</strong> at <code>config/scan_profiles/powerautomate.yaml</code>:
                    <pre className={styles.codeBlock}><code>{`version: 1
profile_name: powerautomate
extends: default

categories:
  powerautomate_flow_icons:
    description: "Power Automate flow action icons"
    selectors:
      - "[data-testid*='flow-action']"
      - ".ms-Button-icon"
    fields:
      - { name: tag, expr: "el.tagName.toLowerCase()" }
      - { name: class, expr: "el.className", max_length: 100 }`}</code></pre>
                  </li>
                  <li>
                    <strong>Create locator profile</strong> at <code>config/locator_profiles/powerautomate.yaml</code>:
                    <pre className={styles.codeBlock}><code>{`version: 1
profile_name: powerautomate
extends: default

icon_strategies:
  - name: "powerautomate_flow_action"
    description: "Power Automate flow action button"
    condition: "icon_name"
    selectors:
      - "[data-testid*='{icon_lower}']"
    require_visible: true
    timeout_ms: 1000`}</code></pre>
                  </li>
                  <li>
                    <strong>Test</strong> — no restart needed (mtime-based hot reload):
                    <pre className={styles.codeBlock}><code>{`# Run unit tests
python -m pytest tests/test_config_loader.py -v

# Verify profile loads
python -c "from src.mcp_server.config_loader import get_scan_profile; \\
import json; print(json.dumps(list(get_scan_profile('powerautomate')['categories'].keys()), indent=2))"`}</code></pre>
                  </li>
                </ol>
              </div>
            </div>

            {/* ═══ Section 5: Safety & Hot Reload ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Safety &amp; Hot Reload</div>
                  <div className={styles.sectionSubtitle}>
                    JS injection prevention, config hot-reload, and backward-compatibility toggle
                  </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-ban" style={{ marginRight: 6, color: '#f5222d' }} />JS Safety Validation</h4>
                <p>
                  The <code>custom_filter</code> field in scan categories allows arbitrary JS expressions.
                  To prevent injection, <code>validate_js_safety()</code> blocks these patterns:
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Blocked Pattern</th><th>Reason</th><th>Example</th></tr>
                  </thead>
                  <tbody>
                    <tr><td><code>eval(...)</code></td><td>Arbitrary code execution</td><td><code>eval('malicious')</code></td></tr>
                    <tr><td><code>Function(...)</code></td><td>Dynamic function creation</td><td><code>Function('return 1')()</code></td></tr>
                    <tr><td><code>fetch(...)</code></td><td>Network requests</td><td><code>fetch('http://evil.com')</code></td></tr>
                    <tr><td><code>localStorage</code></td><td>Storage access</td><td><code>localStorage.setItem(...)</code></td></tr>
                    <tr><td><code>window.location</code></td><td>Navigation hijack</td><td><code>window.location = '...'</code></td></tr>
                    <tr><td><code>document.cookie</code></td><td>Cookie theft</td><td><code>document.cookie</code></td></tr>
                  </tbody>
                </table>
                <p style={{ marginTop: 8 }}>
                  <strong>Safe expressions</strong> use only <code>el</code>, <code>window.getComputedStyle(el)</code>,
                  and attribute accessors.
                </p>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-sync-alt" style={{ marginRight: 6, color: '#52c41a' }} />Config Hot Reload</h4>
                <p>
                  <code>config_loader.py</code> caches profiles by project name, but checks file <code>mtime</code>
                  on each call. When you edit a YAML file:
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Change Type</th><th>Hot Reload?</th><th>Action Required</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>YAML file edited (scan_profiles/*.yaml)</td>
                      <td><span style={{ color: '#52c41a' }}><i className="fas fa-check" /> Yes</span></td>
                      <td>None — next <code>audit_dom</code> call picks up changes</td>
                    </tr>
                    <tr>
                      <td>YAML file edited (locator_profiles/*.yaml)</td>
                      <td><span style={{ color: '#52c41a' }}><i className="fas fa-check" /> Yes</span></td>
                      <td>None — next <code>locate_icon</code> call picks up changes</td>
                    </tr>
                    <tr>
                      <td>Python code changed (config_loader.py, scan_engine.py)</td>
                      <td><span style={{ color: '#f5222d' }}><i className="fas fa-times" /> No</span></td>
                      <td>Restart MCP Server</td>
                    </tr>
                    <tr>
                      <td>New project added (URL pattern in config_loader.py)</td>
                      <td><span style={{ color: '#f5222d' }}><i className="fas fa-times" /> No</span></td>
                      <td>Restart MCP Server</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-toggle-on" style={{ marginRight: 6, color: '#fa8c16' }} />Backward Compatibility Toggle</h4>
                <p>
                  The config-driven scan engine is <strong>opt-in</strong> via environment variable.
                  This ensures existing RunFromStart tests are not affected:
                </p>
                <pre className={styles.codeBlock}><code>{`# Default: inline JS (backward compatible)
# audit_dom uses _build_inline_audit_js() — original hardcoded JS

# Enable config-driven scan engine:
$env:SCAN_ENGINE_ENABLED=1      # PowerShell
export SCAN_ENGINE_ENABLED=1     # Bash
python main.py

# Now audit_dom:
# 1. Detects project from page URL
# 2. Loads merged scan_profile (default + project-specific)
# 3. Generates JS from YAML config
# 4. Falls back to inline JS on any error (graceful degradation)`}</code></pre>
                <p style={{ marginTop: 8 }}>
                  <strong>Fallback chain:</strong> scan_engine → on error → _build_inline_audit_js() → on error → return error status
                </p>
              </div>
            </div>

            {/* ═══ Section 6: AutoHealer — Self-Healing Locator (P6) ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-wrench" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>AutoHealer — Self-Healing Locator (P6)</div>
                  <div className={styles.sectionSubtitle}>
                    When all strategies fail, AutoHealer scans DOM, generates a new strategy, writes it to YAML —
                    next run hits immediately. "First time fails, second time self-heals."
                  </div>
                </div>
              </div>

              {/* ── PO Perspective ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#fa541c' }}>
                  <i className="fas fa-bullhorn" style={{ marginRight: 6 }} />
                  PO View — Why AutoHealer Matters
                </h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th style={{ width: '33%' }}>Metric</th><th style={{ width: '33%' }}>Before AutoHealer</th><th style={{ width: '34%' }}>After AutoHealer</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Debug time per icon issue</strong></td>
                      <td>~1 day (manual YAML edit + restart + test)</td>
                      <td>0 minutes (auto-heals on 2nd run)</td>
                    </tr>
                    <tr>
                      <td><strong>False-fail rate</strong></td>
                      <td>~15% of failures are locator issues</td>
                      <td>≤ 3% (AutoHealer catches most)</td>
                    </tr>
                    <tr>
                      <td><strong>Page-rebuild resilience</strong></td>
                      <td>Every page update breaks tests</td>
                      <td>AutoHealer learns new selectors automatically</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── BA 1: Workflow ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#1890ff' }}>
                  <i className="fas fa-route" style={{ marginRight: 6 }} />
                  BA View — Self-Healing Workflow
                </h4>
                <div className={styles.flowDiagram}>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodeRed}`}>
                      <strong>Run 1</strong><br />Step "click icon 'X'"<br /><small>page_executor._locate_page_icon fails</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeOrange}`}>
                      <strong>_locator_failed=true</strong><br />playwright_manager<br /><small>triggers _locator_fallback()</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>LocatorEngine</strong><br />runs all YAML strategies<br /><small>class_based → sibling → hover_scan → ...</small>
                    </div>
                  </div>
                  <div className={styles.flowRow}>
                    <div className={`${styles.flowNode} ${styles.flowNodePurple}`}>
                      <strong>All strategies fail?</strong><br />AutoHealer.learn_from_failure()<br /><small>scans DOM → ranks candidates</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeGreen}`}>
                      <strong>Generate + Write</strong><br />new strategy → YAML<br /><small>clear_cache() in finally block</small>
                    </div>
                    <div className={styles.flowArrow}><i className="fas fa-arrow-right" /></div>
                    <div className={`${styles.flowNode} ${styles.flowNodeBlue}`}>
                      <strong>Run 2</strong><br />same step<br /><small>new strategy hits immediately ✓</small>
                    </div>
                  </div>
                </div>
              </div>

              {/* ── BA 2: Data Contract ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#52c41a' }}>
                  <i className="fas fa-check-circle" style={{ marginRight: 6 }} />
                  BA View — New Data Fields (Frontend Contract)
                </h4>
                <p>
                  When <code>_locator_fallback()</code> runs, the step result JSON includes these new fields:
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Field</th><th>Type</th><th>When Present</th><th>Meaning</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>_locator_failed</code></td>
                      <td>boolean</td>
                      <td>Original locator failed</td>
                      <td>Triggers fallback flow</td>
                    </tr>
                    <tr>
                      <td><code>_locator_icon_name</code></td>
                      <td>string</td>
                      <td>With <code>_locator_failed</code></td>
                      <td>Icon name that failed</td>
                    </tr>
                    <tr>
                      <td><code>_locator_target_text</code></td>
                      <td>string</td>
                      <td>With <code>_locator_failed</code></td>
                      <td>Target text used for matching</td>
                    </tr>
                    <tr>
                      <td><code>_locator_fallback</code></td>
                      <td>boolean</td>
                      <td>After fallback runs</td>
                      <td>Marks step as "self-healed" or "fallback attempted"</td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}>Scenario Matrix</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Scenario</th><th>status</th><th>_locator_failed</th><th>_locator_fallback</th><th>Frontend Display</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Original locator success</td>
                      <td>passed</td>
                      <td>—</td>
                      <td>—</td>
                      <td>Green ✓ (normal)</td>
                    </tr>
                    <tr>
                      <td>LocatorEngine self-heal success</td>
                      <td>passed</td>
                      <td>true</td>
                      <td>true</td>
                      <td>Green ✓ + heal badge</td>
                    </tr>
                    <tr>
                      <td>AutoHealer learned + self-heal</td>
                      <td>passed</td>
                      <td>true</td>
                      <td>true</td>
                      <td>Green ✓ + heal badge (learned)</td>
                    </tr>
                    <tr>
                      <td>Fallback also failed</td>
                      <td>failed</td>
                      <td>true</td>
                      <td>true</td>
                      <td>Red ✗ + "locator failed"</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── AutoHealer Scoring ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-star-half-alt" style={{ marginRight: 6, color: '#fa8c16' }} />AutoHealer Candidate Scoring</h4>
                <p>
                  When AutoHealer scans audit_dom results, it ranks candidate elements by score:
                </p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Signal</th><th>Score</th><th>Why</th></tr>
                  </thead>
                  <tbody>
                    <tr><td>Match in aria-label</td><td>+50</td><td>Highest confidence — explicit accessibility label</td></tr>
                    <tr><td>Match in title attribute</td><td>+40</td><td>Native tooltip text</td></tr>
                    <tr><td>Match in data-tooltip</td><td>+35</td><td>Framework tooltip (Ant/Element)</td></tr>
                    <tr><td>Visible element</td><td>+25</td><td>Must be visible to be clickable</td></tr>
                    <tr><td>Class keyword match</td><td>+20</td><td>Partial class match (e.g. "switch" in class)</td></tr>
                    <tr><td>Tag is button</td><td>+15</td><td>Buttons are more likely targets</td></tr>
                    <tr><td>cursor: pointer</td><td>+10</td><td>Visual clickability hint</td></tr>
                  </tbody>
                </table>
                <p style={{ marginTop: 8 }}>
                  <strong>Output:</strong> Top candidate → generate CSS selector → write strategy to
                  <code>{`config/locator_profiles/{project}.yaml`}</code> → <code>clear_cache()</code> in finally block.
                </p>
              </div>

              {/* ── P6 Bug Fixes ── */}
              <div className={styles.infoBox}>
                <h4><i className="fas fa-bug" style={{ marginRight: 6, color: '#f5222d' }} />P6 Bug Fixes (This Release)</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Issue</th><th>Root Cause</th><th>Fix</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>any()</code> not defined in condition eval</td>
                      <td>eval namespace lacked <code>any</code>/<code>all</code> builtins; generator expressions couldn't access locals</td>
                      <td>Pass namespace as globals (not locals) so generator expressions see variables</td>
                    </tr>
                    <tr>
                      <td>AutoHealer cache not refreshed on write failure</td>
                      <td><code>clear_cache()</code> was after <code>_write_strategy()</code> — skipped on exception</td>
                      <td>Moved <code>clear_cache()</code> to <code>finally</code> block; catch write exceptions</td>
                    </tr>
                    <tr>
                      <td>Tooltip element returned as click target</td>
                      <td>Pass 1c tooltip reverse-lookup matched hidden <code>.ant-tooltip-inner</code></td>
                      <td>page_executor discards tooltip elements; sets <code>_locator_failed=true</code></td>
                    </tr>
                    <tr>
                      <td>ctf-trigger button mis-clicked</td>
                      <td>Wrong selector <code>document-header-switch</code> in flow.yaml</td>
                      <td>Replaced with <code>button.ctf-trigger</code> + <code>svg.ctf-config-icon</code> + hover_scan</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── Lock Script Compatibility ── */}
              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Lock Script Compatibility</div>
                  Lock scripts store the <strong>execution path</strong> (which tool to call with what params),
                  not the locator strategy. When AutoHealer updates <code>flow.yaml</code>, Lock scripts are
                  <strong> not affected</strong> — they still call <code>click_icon</code>, and the locator
                  engine picks up the new strategy automatically. No Lock script migration needed.
                </div>
              </div>

              {/* ── HealRouter: AutoHeal 的进化 —— 统一自愈分发器 ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#722ed1' }}>
                  <i className="fas fa-project-diagram" style={{ marginRight: 6 }} />
                  HealRouter — AutoHeal 的进化（统一自愈分发器）
                </h4>
                <p>
                  传统 AutoHeal 是<strong>唯一同 run 自愈路径</strong>——对所有失败都重新生成 Playwright 脚本。
                  但当根因是<strong>路由错误</strong>（如 Confirm 按钮在 modal 里，却被路由到 form），
                  AutoHeal 重试 3 次都在 form 里找，永远失败。
                </p>
                <p style={{ marginTop: 8 }}>
                  <strong>HealRouter</strong> 在 audit_dom 采集后、自愈分发前，先<strong>分类根因</strong>，再决定走哪条路：
                </p>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.9, background: '#f9f0ff', color: '#531dab', padding: 16, borderRadius: 8, marginTop: 8 }}>
                  Step 失败 → audit_dom 采集 → HealRouter 分类根因<br />
                  │<br />
                  ├─ AutoHeal 脚本（状态问题）<br />
                  │    dropdown 没展开 → 前置点击 .ant-select<br />
                  │    skeleton 没消失 → 等待 .skeleton-box hidden<br />
                  │    spinner 加载中 → 等待 .ms-Spinner hidden<br />
                  │<br />
                  ├─ AutoHeal 标签替换（语义问题）<br />
                  │    actual_label 与 original 不符 → 用真实标签重试<br />
                  │<br />
                  ├─ LMSL 同 run 重路由（路由问题）★ 战略核心<br />
                  │    modals 存在 + 通用按钮不在 form → 重新 RouteViaLlmAsync<br />
                  │    LLM 看到 modals → context=modal → ModalExecutor 找到按钮<br />
                  │    <strong>★ 铁掌水上漂：同 run 内一步一过，不需要 Run #2</strong><br />
                  │<br />
                  └─ 默认 LLM 重试（兜底）<br />
                       重新 GeneratePlaywrightScript
                </div>
              </div>

              {/* ── HealSignal: 执行前的 DOM 信号 ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#13c2c2' }}>
                  <i className="fas fa-satellite-dish" style={{ marginRight: 6 }} />
                  HealSignal — 执行前的 DOM 信号采集
                </h4>
                <p>
                  <strong>关键洞察</strong>：audit_dom 当前只在<strong>失败后</strong>采集，看到的是错误状态。
                  但 HealRouter 判断"路由错误"需要<strong>执行前</strong>的 DOM 状态。
                  例如导航到错误页面时，失败后的 audit_dom 看到的是错误页面（可能没有 modal），判断失效。
                </p>
                <p style={{ marginTop: 8 }}>
                  <strong>方案</strong>：在内存传递简化版 HealSignal（不加新表），复用 Step N 成功后的 verify 快照
                  ——本质上就是 Step N+1 执行前的状态：
                </p>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.9, background: '#e6fffb', color: '#006d75', padding: 16, borderRadius: 8, marginTop: 8 }}>
                  Step N 执行成功 → McpVerifyPage 采集 audit_dom summary<br />
                  │<br />
                  ▼<br />
                  ExtractHealSignal(summary) → _lastStepHealSignal（内存，&lt; 1KB）<br />
                  │  字段：HasModal / ModalButtons / AntSelectCount /<br />
                  │       SkeletonCount / MenuItems / VisibleButtons ...<br />
                  │<br />
                  ▼<br />
                  Step N+1 执行 → 失败<br />
                  │<br />
                  ▼<br />
                  HealRouter.Classify(_lastStepHealSignal, step.Action) → 策略<br />
                  │<br />
                  ▼<br />
                  分发到 AutoHeal / LMSL-ReRoute / Default
                </div>
                <p style={{ marginTop: 8 }}>
                  <strong>边界处理</strong>：Step 1 无前置 verify → 执行前快速采集一次（&lt; 300ms）；
                  信号为空 → 走 DefaultRetry 兜底。<strong>主力 audit_dom 仍是 fail 后的完整采集</strong>，
                  HealSignal 只是够用就行的简化版。
                </p>
              </div>

              {/* ── HealRouter 决策矩阵 ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#fa8c16' }}>
                  <i className="fas fa-table" style={{ marginRight: 6 }} />
                  HealRouter 决策矩阵
                </h4>
                <p>根据 HealSignal 字段判断走哪条自愈路径：</p>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>HealSignal 信号</th><th>条件</th><th>策略</th><th>原理</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>HasModal + ModalButtons</td>
                      <td>modal 存在 + 目标是通用按钮(Confirm/Cancel/OK) + 不在 FormButtons</td>
                      <td><span className={`${styles.tag} ${styles.tagPurple}`}>LmslReRoute</span></td>
                      <td>按钮在 modal footer，context 路由错</td>
                    </tr>
                    <tr>
                      <td>AntSelectCount / DropdownOpen</td>
                      <td>ant-select &gt; 0 且 dropdown 未展开</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>AutoHealScript</span></td>
                      <td>dropdown 没展开，前置点击</td>
                    </tr>
                    <tr>
                      <td>SkeletonCount</td>
                      <td>skeleton-box &gt; 0</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>AutoHealScript</span></td>
                      <td>页面没加载完，等待</td>
                    </tr>
                    <tr>
                      <td>SpinnerCount</td>
                      <td>ms-Spinner &gt; 0</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>AutoHealScript</span></td>
                      <td>加载中，等待</td>
                    </tr>
                    <tr>
                      <td>MenuItems + navigate step</td>
                      <td>目标菜单不在 MenuItems</td>
                      <td><span className={`${styles.tag} ${styles.tagPurple}`}>LmslReRoute</span></td>
                      <td>导航路由错，重路由</td>
                    </tr>
                    <tr>
                      <td>TableCount + table_* step</td>
                      <td>表格数量 = 0</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>AutoHealScript</span></td>
                      <td>表格没渲染，等待</td>
                    </tr>
                    <tr>
                      <td>无匹配信号</td>
                      <td>—</td>
                      <td><span className={`${styles.tag} ${styles.tagGrey}`}>DefaultRetry</span></td>
                      <td>兜底，LLM 重生成脚本</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {/* ── LMSL 同 run vs 跨 run ── */}
              <div className={styles.infoBox}>
                <h4 style={{ color: '#eb2f96' }}>
                  <i className="fas fa-exchange-alt" style={{ marginRight: 6 }} />
                  LMSL 同 run vs 跨 run —— 互补关系
                </h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>维度</th><th>跨 run LMSL（已实现）</th><th>同 run LMSL-ReRoute（HealRouter P3）</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>数据源</strong></td>
                      <td>DB 里的 AuditDomRecordEntity</td>
                      <td>当前 run 的 HealSignal（内存）</td>
                    </tr>
                    <tr>
                      <td><strong>触发时机</strong></td>
                      <td>下次 run 的路由前</td>
                      <td>当前 run 的 AutoHeal 重试时</td>
                    </tr>
                    <tr>
                      <td><strong>延迟</strong></td>
                      <td>0（下次 run 即生效）</td>
                      <td>0（同 run 即生效）</td>
                    </tr>
                    <tr>
                      <td><strong>适用场景</strong></td>
                      <td>积累历史记忆，越测越聪明</td>
                      <td><strong>铁掌水上漂，一步一过</strong></td>
                    </tr>
                    <tr>
                      <td><strong>是否需要第一次失败</strong></td>
                      <td>是（Run #1 必须失败采集）</td>
                      <td><strong>否（同 run 即自愈）</strong></td>
                    </tr>
                  </tbody>
                </table>
                <p style={{ marginTop: 8 }}>
                  <strong>战略价值</strong>：HealRouter P3 实现后，Step9 "点击 Confirm" 在<strong>同一次 run 内</strong>
                  即可自愈——失败后 audit_dom 采集到 modals → HealRouter 判定 LmslReRoute →
                  用 inline memory 重新 RouteViaLlmAsync → LLM 看到 modals → 路由 context=modal →
                  ModalExecutor 找到 Confirm → <strong>同 run 通过</strong>。不需要 Run #2。
                </p>
              </div>
            </div>

            {/* ═══ Section 7: Testing & Verification ═══ */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-vial" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Testing &amp; Verification</div>
                  <div className={styles.sectionSubtitle}>
                  142 unit tests covering config loading, JS generation, locator dispatch, hover_scan, AutoHealer, and fallback
                </div>
                </div>
              </div>

              <div className={styles.infoBox}>
                <h4><i className="fas fa-list-check" style={{ marginRight: 6, color: '#52c41a' }} />Test Suite Overview</h4>
                <table className={styles.guideTable}>
                  <thead>
                    <tr><th>Test File</th><th>Coverage</th><th>Test Count</th></tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>test_config_loader.py</code></td>
                      <td>Project detection, profile loading, deep-merge, cache</td>
                      <td><strong>25</strong></td>
                    </tr>
                    <tr>
                      <td><code>test_scan_engine.py</code></td>
                      <td>JS generation, safety validation, category types</td>
                      <td><strong>22</strong></td>
                    </tr>
                    <tr>
                      <td><code>test_locator_engine.py</code></td>
                      <td>Placeholder rendering, keyword extraction, strategy dispatch, hover_scan, any()/all() conditions</td>
                      <td><strong>45</strong></td>
                    </tr>
                    <tr>
                      <td><code>test_audit_dom_p5.py</code></td>
                      <td>Toggle, fallback, error handling</td>
                      <td><strong>17</strong></td>
                    </tr>
                    <tr>
                      <td><code>test_auto_healer.py</code></td>
                      <td>Candidate scoring, strategy generation, YAML write, clear_cache in finally</td>
                      <td><strong>18</strong></td>
                    </tr>
                    <tr>
                      <td><code>test_engine_self_healing.py</code></td>
                      <td>LocatorEngine + AutoHealer integration, fallback flow</td>
                      <td><strong>15</strong></td>
                    </tr>
                    <tr style={{ background: '#f6ffed' }}>
                      <td><strong>Total</strong></td>
                      <td><strong>All P1~P6 phases</strong></td>
                      <td><strong>142 passing</strong></td>
                    </tr>
                  </tbody>
                </table>

                <h4 style={{ marginTop: 16 }}><i className="fas fa-terminal" style={{ marginRight: 6, color: '#1890ff' }} />Run Tests</h4>
                <pre className={styles.codeBlock}><code>{`# Run all config-driven + self-healing tests
cd CN_Digital_AITesting_MCPPlaywrightCMP
python -m pytest tests/test_config_loader.py tests/test_scan_engine.py \\
                 tests/test_locator_engine.py tests/test_audit_dom_p5.py \\
                 tests/test_auto_healer.py tests/test_engine_self_healing.py -v

# Run with coverage
python -m pytest tests/ --cov=src/mcp_server --cov-report=term-missing`}</code></pre>
              </div>
            </div>

            <div className={styles.guideFooter}>
              Scan &amp; Locator Config — Config-Driven DOM Audit &middot; YAML Profiles &middot; Hot Reload &middot; JS Safety &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 7: Probe Mechanism — Detect → Verify → Decide → Recover
       *  Universal probe functions shared across all executors
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'probe-mechanism' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-search" /> Universal Probe Mechanism
              </div>
              <h1>Probe Mechanism<br />Detect → Verify → Decide → Recover</h1>
              <p className={styles.heroDesc}>
                A shared <code>probes.py</code> module that injects reusable probe functions into
                all three executors (Form / Table / Page). Replaces scattered, duplicated
                click/disabled/icon-matching logic with one battle-tested <code>PROBES_CODE</code> string constant.
                Every click is verified, every failure triggers UI recovery.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-06-25</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> 1 PO · 2 BA · 10 Playwright Experts Reviewed</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-cube" /> P3 Phase Completed</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-vial" /> 162 Unit Tests Passing</span>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-shield-alt" /> Click-Verify-Recover</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Design Philosophy ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-lightbulb" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Design Philosophy: Four-Step Probe Pattern</div>
                  <div className={styles.sectionSubtitle}>
                    Every interaction follows the same defensive flow — no blind clicks
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────┐
│  STEP 1: DETECT (Probe)                                     │
│  ├─ _find_icon() — locate ellipsis / edit / delete icon     │
│  ├─ _probes_normalize_icon() — map "三个点" → "ellipsis"     │
│  └─ _is_element_disabled() — check permission/aria-disabled │
└─────────────────────────┬───────────────────────────────────┘
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 2: VERIFY (Check preconditions)                       │
│  ├─ Menu already open? → skip open step                     │
│  ├─ Element visible? → scroll into view                     │
│  └─ Has children? → avoid empty menu                        │
└─────────────────────────┬───────────────────────────────────┘
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 3: DECIDE (Click with strategy)                       │
│  ├─ click(force=True) → standard click                      │
│  ├─ hover() → Ant Design hover-triggered menu               │
│  └─ evaluate("el.click()") → JS fallback                    │
└─────────────────────────┬───────────────────────────────────┘
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  STEP 4: RECOVER (On failure — ALWAYS)                      │
│  └─ _click_blank_to_dismiss() → Escape + body click         │
│     Closes dropdown/popover/modal overlay                   │
│     Prevents UI pollution for next step                     │
└─────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key Insight: Click Failure Must Always Recover UI State</div>
                  Before this pattern, a failed click on an ellipsis would leave the dropdown open,
                  polluting the next step's DOM. Now <strong>every failure path</strong> calls
                  <code>_click_blank_to_dismiss()</code> — pressing Escape, clicking body at (10,10),
                  then Escape again — guaranteeing a clean slate for the next step.
                </div>
              </div>
            </div>

            {/* ─── Section 2: Module Architecture ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Module Architecture: One Source, Three Consumers</div>
                  <div className={styles.sectionSubtitle}>
                    PROBES_CODE is a string constant embedded into each executor's template
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`┌──────────────────────────────────────────────────────────────┐
│  probes.py                                                   │
│  ┌────────────────────────────────────────────────────────┐ │
│  │  PROBES_CODE = ''' ... '''   (string constant)          │ │
│  │                                                        │ │
│  │  Functions inside:                                     │ │
│  │   • _click_blank_to_dismiss()  — UI recovery            │ │
│  │   • _is_element_disabled(el)    — permission check      │ │
│  │   • _find_icon(scope, name)     — icon locator          │ │
│  │   • _probes_normalize_icon()    — alias mapping         │ │
│  │   • _probes_click_menu_item()   — menu item click       │ │
│  └────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
          │ │ │
     ┌────┘ │ └────┐
     ▼      ▼      ▼
┌────────┐ ┌────────┐ ┌────────┐
│ table_ │ │ form_  │ │ page_  │
│executor│ │executor│ │executor│
│  .py   │ │  .py   │ │  .py   │
└────────┘ └────────┘ └────────┘
     │          │          │
     ▼          ▼          ▼
  _SAMPLE_CODE_TEMPLATE = '''...''' + PROBES_CODE + '''...'''

Why string constant (not import)?
  • Executors generate sample_code at runtime → embedded in try{} template
  • encode_custom_code() does dedent + indent → base64
  • PROBES_CODE accesses global 'page' variable (Playwright page object)`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why String Constant Instead of Python Import?</div>
                  The executors generate <code>sample_code</code> strings at runtime, which are then
                  processed by <code>encode_custom_code()</code> (dedent → indent 8 spaces → embed in
                  <code>try:</code> block → base64 encode). The probe functions must be embedded
                  <strong>inside</strong> this generated code, not imported — because the code runs in
                  an isolated <code>__exec__()</code> sandbox with only <code>page</code> injected as
                  a global.
                </div>
              </div>
            </div>

            {/* ─── Section 3: Core Functions Reference ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-code" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Core Functions Reference</div>
                  <div className={styles.sectionSubtitle}>5 probe functions — each with a single responsibility</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Function</th>
                      <th>Purpose</th>
                      <th>Returns</th>
                      <th>Called By</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>_click_blank_to_dismiss()</code></td>
                      <td>UI recovery — Escape + body click + Escape. Closes dropdowns, popovers, modal overlays.</td>
                      <td><code>None</code> (fire-and-forget, wrapped in try/except)</td>
                      <td>All 3 executors (on failure paths)</td>
                    </tr>
                    <tr>
                      <td><code>_is_element_disabled(el)</code></td>
                      <td>Permission check — native disabled, aria-disabled, framework disabled classes.</td>
                      <td><code>True</code> / <code>False</code></td>
                      <td>Table, Form, Page (before click)</td>
                    </tr>
                    <tr>
                      <td><code>_find_icon(scope, icon_name)</code></td>
                      <td>Icon locator — semantic aria-label + Ant Design anticon-* + project-specific selectors.</td>
                      <td><code>Locator</code> / <code>None</code></td>
                      <td>Table (ellipsis), Page (icon clicks)</td>
                    </tr>
                    <tr>
                      <td><code>_probes_normalize_icon(name)</code></td>
                      <td>Alias mapping — "三个点" → "ellipsis", "more" → "ellipsis", case-insensitive.</td>
                      <td><code>str</code> (standardized icon name)</td>
                      <td>_find_icon (internally)</td>
                    </tr>
                    <tr>
                      <td><code>_probes_click_menu_item(menu_text)</code></td>
                      <td>Universal menu item click — 4-tier fallback: ant-dropdown → el-dropdown → role=menuitem → li.</td>
                      <td><code>True</code> / <code>"DISABLED"</code> / <code>False</code></td>
                      <td>Table (_click_ellipsis_menu_item)</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 4: Icon Alias Mapping ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-icons" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Icon Alias Mapping</div>
                  <div className={styles.sectionSubtitle}>Bilingual (EN/ZH) alias → standard icon name resolution</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Standard Icon</th>
                      <th>English Aliases</th>
                      <th>Chinese Aliases</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>ellipsis</code></td>
                      <td>three dot, 3-dot, kebab, more, more actions</td>
                      <td>三个点, 省略号, 三点, 更多操作</td>
                    </tr>
                    <tr>
                      <td><code>edit</code></td>
                      <td>pencil</td>
                      <td>编辑, 铅笔</td>
                    </tr>
                    <tr>
                      <td><code>delete</code></td>
                      <td>trash</td>
                      <td>删除, 垃圾桶</td>
                    </tr>
                    <tr>
                      <td><code>view</code></td>
                      <td>eye</td>
                      <td>查看, 眼睛</td>
                    </tr>
                    <tr>
                      <td><code>close</code></td>
                      <td>x</td>
                      <td>关闭, 叉</td>
                    </tr>
                    <tr>
                      <td><code>setting</code></td>
                      <td>gear</td>
                      <td>设置, 齿轮</td>
                    </tr>
                    <tr>
                      <td><code>refresh</code></td>
                      <td>reload</td>
                      <td>刷新</td>
                    </tr>
                    <tr>
                      <td><code>plus</code></td>
                      <td>—</td>
                      <td>添加, 新增, 加号</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarning}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#fa8c16' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Review Fix #5: Substring Matching Was Too Aggressive</div>
                  The original code used bidirectional substring matching
                  (<code>_raw in _alias or _alias in _raw</code>), which caused false positives:
                  <code>"mo"</code> would match <code>"more"</code> → incorrectly return "ellipsis".
                  Fixed to <strong>exact match + prefix match only</strong> (<code>_raw.startswith(_alias)</code>).
                  4 unit tests verify no false positives on short prefixes.
                </div>
              </div>
            </div>

            {/* ─── Section 5: Disabled/Permission Detection ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-lock" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Disabled / Permission Detection</div>
                  <div className={styles.sectionSubtitle}>Multi-framework disabled state detection via JS evaluate</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ marginBottom: 12 }}>
                  The <code>_is_element_disabled(el)</code> function uses a two-tier strategy:
                </p>
                <ol style={{ marginLeft: 20, marginBottom: 12, lineHeight: 1.8 }}>
                  <li><strong>Native API</strong>: <code>await el.is_disabled(timeout=500)</code> — Playwright's built-in check</li>
                  <li><strong>JS Evaluate fallback</strong>: Walks up to the closest actionable ancestor and checks:
                    <ul style={{ marginLeft: 20, marginTop: 4 }}>
                      <li><code>aria-disabled="true"</code></li>
                      <li><code>hasAttribute('disabled')</code></li>
                      <li><code>target.disabled === true</code> (form elements)</li>
                      <li>Class name regex: <code>/(disabled|is-disabled|ant-btn-disabled|el-button--disabled|ant-dropdown-menu-item-disabled|el-dropdown-menu__item--disabled)/i</code></li>
                    </ul>
                  </li>
                </ol>
                <div style={{ background: '#0a1a2f', color: '#95de64', padding: 16, borderRadius: 8, fontFamily: 'monospace', fontSize: 12, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`# Closest actionable ancestor selector (in JS):
node.closest('button,[role="button"],a,input,[aria-disabled],
  .ant-btn,.el-button,
  .ant-dropdown-menu-item,.el-dropdown-menu__item,
  [role="menuitem"]') || node`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why Not Just Use is_disabled()?</div>
                  Playwright's <code>is_disabled()</code> only checks the native <code>disabled</code>
                  attribute. Frameworks like Ant Design and Element UI use <strong>class-based disabled
                  states</strong> (e.g., <code>ant-btn-disabled</code>) without setting the native
                  attribute. The JS fallback catches these cases, plus <code>aria-disabled</code> for
                  accessibility-compliant components.
                </div>
              </div>
            </div>

            {/* ─── Section 6: Menu Item Click Fallback Chain ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-list" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Menu Item Click: 4-Tier Fallback Chain</div>
                  <div className={styles.sectionSubtitle}>_probes_click_menu_item tries 4 selector strategies</div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.8, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`Input: menu_text = "Edit"

┌─ Tier 1: Ant Design ──────────────────────────────────────────┐
│  .ant-dropdown-menu-title-content get_by_text("Edit")        │
│  → if disabled: return "DISABLED"                             │
│  → click(force=True) → return True                           │
└──────────────────────────────────────────────────────────────┘
              ↓ (not found)
┌─ Tier 2: Element UI ──────────────────────────────────────────┐
│  .el-dropdown-menu__item get_by_text("Edit")                 │
│  → if disabled: return "DISABLED"                             │
│  → click(force=True) → return True                           │
└──────────────────────────────────────────────────────────────┘
              ↓ (not found)
┌─ Tier 3: ARIA role ──────────────────────────────────────────┐
│  [role='menuitem'] get_by_text("Edit")                       │
│  → if disabled: return "DISABLED"                             │
│  → click(force=True) → return True                           │
└──────────────────────────────────────────────────────────────┘
              ↓ (not found)
┌─ Tier 4: Generic li ─────────────────────────────────────────┐
│  li get_by_text("Edit")                                      │
│  → if disabled: return "DISABLED"                             │
│  → click(force=True) → return True                           │
└──────────────────────────────────────────────────────────────┘
              ↓ (not found)
        return False`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Review Fix #2: Eliminated Duplicate Disabled Checks</div>
                  The old <code>_click_ellipsis_menu_item</code> had <strong>inline</strong> disabled
                  detection (checking <code>_cls</code> and <code>_aria</code> manually for each menu
                  item). This duplicated <code>_is_element_disabled</code> logic. Refactored to delegate
                  to <code>_probes_click_menu_item</code>, which uses the centralized
                  <code>_is_element_disabled</code> function — one source of truth.
                </div>
              </div>
            </div>

            {/* ─── Section 7: Integration Example ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-puzzle-piece" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Integration: How Executors Embed PROBES_CODE</div>
                  <div className={styles.sectionSubtitle}>3-line integration pattern</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ marginBottom: 8 }}>Each executor imports <code>PROBES_CODE</code> and concatenates it into its template:</p>
                <div style={{ background: '#0a1a2f', color: '#95de64', padding: 16, borderRadius: 8, fontFamily: 'monospace', fontSize: 12, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`# table_executor.py (same pattern in form_executor.py & page_executor.py)

from .probes import PROBES_CODE

_SAMPLE_CODE_TEMPLATE = '''import json as _json
import asyncio as _asyncio
''' + PROBES_CODE + '''
# Parse StructuredIntent
_intent = _json.loads('__INTENT_JSON__')
# ... executor-specific logic ...

# On click failure — ALWAYS recover UI state:
await _click_blank_to_dismiss()
return _json.dumps({"status": "failed", "error": "..."})
'''

def build_table_executor_sample_code(intent_json: str) -> str:
    safe_intent = intent_json.replace("\\\\", "\\\\\\\\").replace("'", "\\\\'")
    return _SAMPLE_CODE_TEMPLATE.replace("__INTENT_JSON__", safe_intent)`}</pre>
                </div>
              </div>
            </div>

            {/* ─── Section 8: Expert Review Findings ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-clipboard-check" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Expert Review Findings &amp; Fixes</div>
                  <div className={styles.sectionSubtitle}>10 Playwright experts reviewed — 6 issues found and fixed</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Issue</th>
                      <th>Severity</th>
                      <th>Fix</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td>3 probe functions (<code>_probes_click_verified</code>, <code>_probes_locate_with_anchor_fallback</code>) defined but never called — dead code inflating sample_code by ~100 lines</td>
                      <td><span style={{ color: '#cf1322' }}>Major</span></td>
                      <td>Deleted both functions; kept only <code>_probes_click_menu_item</code> which is actually called</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><code>_click_ellipsis_menu_item</code> had inline disabled detection duplicating <code>_is_element_disabled</code></td>
                      <td><span style={{ color: '#cf1322' }}>Major</span></td>
                      <td>Refactored to delegate to <code>_probes_click_menu_item</code> → <code>_is_element_disabled</code></td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td>Each sample_code bloated by ~100 lines of unused probe functions</td>
                      <td><span style={{ color: '#fa8c16' }}>Medium</span></td>
                      <td>Removed dead code → table_executor 62K→58K, form/page each −1.9K</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><code>_asyncio.get_event_loop().time()</code> deprecated in Python 3.10+</td>
                      <td><span style={{ color: '#faad14' }}>Minor</span></td>
                      <td>Replaced with <code>time.monotonic()</code> (no deprecation warning)</td>
                    </tr>
                    <tr>
                      <td>5</td>
                      <td>Bidirectional substring matching caused false positives (<code>"mo"</code> → "ellipsis")</td>
                      <td><span style={{ color: '#faad14' }}>Minor</span></td>
                      <td>Changed to exact match + prefix match; 4 unit tests verify no false positives</td>
                    </tr>
                    <tr>
                      <td>6</td>
                      <td><code>button[aria-label*='action']</code> selector too broad (matches "Action Plan" button)</td>
                      <td><span style={{ color: '#faad14' }}>Minor</span></td>
                      <td>Removed; kept only exact <code>button[aria-label='more']</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 9: Test Coverage ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-vial" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Unit Test Coverage</div>
                  <div className={styles.sectionSubtitle}>162 tests across 13 test classes — all passing</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Test Class</th>
                      <th>Focus</th>
                      <th>Test Count</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr><td>TestProbesCodeStringIntegrity</td><td>Function definitions present, dead code absent</td><td>~15</td></tr>
                    <tr><td>TestProbesCodeSyntax</td><td>PROBES_CODE compiles in template</td><td>2</td></tr>
                    <tr><td>TestProbesNormalizeIcon</td><td>Icon alias mapping (EN/ZH, case, prefix)</td><td>~50</td></tr>
                    <tr><td>TestIsElementDisabled</td><td>JS expression patterns present</td><td>3</td></tr>
                    <tr><td>TestClickBlankToDismiss</td><td>UI recovery function structure</td><td>5</td></tr>
                    <tr><td>TestProbesClickMenuItem</td><td>Menu click function &amp; fallback selectors</td><td>10</td></tr>
                    <tr><td>TestFindIcon</td><td>Icon locator selectors</td><td>10</td></tr>
                    <tr><td>TestTableExecutorIntegration</td><td>Table executor embeds &amp; calls probes</td><td>7</td></tr>
                    <tr><td>TestFormExecutorIntegration</td><td>Form executor embeds probes</td><td>6</td></tr>
                    <tr><td>TestPageExecutorIntegration</td><td>Page executor embeds probes</td><td>6</td></tr>
                    <tr><td>TestAllExecutorsCompile</td><td>All executors compile for 20 intent types</td><td>20</td></tr>
                    <tr><td>TestIconAliasCompleteness</td><td>All standard icons &amp; Chinese aliases</td><td>~28</td></tr>
                    <tr><td>TestProbesCodeIndentation</td><td>Indentation rules (4-space, no trailing ws)</td><td>3</td></tr>
                  </tbody>
                </table>
                <div style={{ marginTop: 12, padding: 12, background: '#f6ffed', border: '1px solid #b7eb8f', borderRadius: 6 }}>
                  <strong style={{ color: '#389e0d' }}>
                    <i className="fas fa-check-circle" /> Result: 162 passed in 2.25s
                  </strong>
                  <span style={{ marginLeft: 8, color: '#595959' }}>Run: <code>python -m pytest tests/test_probes.py -v</code></span>
                </div>
              </div>
            </div>

            {/* ─── Section 10: Best Practices ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-bestPractice" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Best Practices for Probe Functions</div>
                  <div className={styles.sectionSubtitle}>Rules derived from the expert review</div>
                </div>
              </div>

              <div className={styles.card}>
                <ol style={{ marginLeft: 20, lineHeight: 2 }}>
                  <li><strong>Always verify after click</strong> — Don't assume click succeeded. Use <code>wait_for(state="visible")</code> to confirm dropdown appeared.</li>
                  <li><strong>Always recover on failure</strong> — Every <code>return False</code> path must call <code>_click_blank_to_dismiss()</code> first.</li>
                  <li><strong>Use exact match over substring</strong> — Substring matching causes false positives (see Review Fix #5).</li>
                  <li><strong>Use force=True for menu items</strong> — Ant Design dropdowns may have overlay interception; force bypasses it.</li>
                  <li><strong>Try hover after click fails</strong> — Some Ant Design menus are <code>trigger=hover</code>, not <code>trigger=click</code>.</li>
                  <li><strong>Check disabled BEFORE click</strong> — Use <code>_is_element_disabled()</code> to return "DISABLED" status, not a generic failure.</li>
                  <li><strong>Multi-framework fallback</strong> — Always try Ant Design → Element UI → ARIA → generic selectors.</li>
                  <li><strong>No deprecated APIs</strong> — Avoid <code>_asyncio.get_event_loop()</code> (Python 3.10+ deprecation); use <code>time.monotonic()</code>.</li>
                </ol>
              </div>

              <div className={styles.guideFooter}>
                Probe Mechanism — Universal Detect/Verify/Decide/Recover &middot; 5 Core Functions &middot; 162 Unit Tests &middot; 10 Expert Reviews &middot; Centific 2026
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 9: Probe Verify Engine — audit_dom + Heuristic URL Gate
       *  The CURRENT architecture: probe (data collection) → verify (decision)
       *  → gate (orchestrator) → recover (driver reset)
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'verify-engine' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-shield-halved" /> Probe Verify Engine
              </div>
              <h1>Probe Verify Engine<br />Collect → Verify → Gate → Recover</h1>
              <p className={styles.heroDesc}>
                A four-layer defense that turns the <code>audit_dom</code> tool from a passive
                DOM logger into an active <strong>verify gate</strong>. Built on top of the
                existing Probe Mechanism, this engine inspects URL drift, validates step-action
                semantics, and short-circuits wrong-page execution before downstream steps burn
                60s timeouts. Includes <strong>Crash Recovery</strong> for Playwright driver
                death — the silent killer that previously left every subsequent case stuck on
                <code>Connection closed</code>.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-06-30</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> 1 PM · 2 BAs · 3 Architects Reviewed</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-cube" /> P0+P1+P3 Phases Shipped</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-vial" /> 29 Unit Tests Passing</span>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-fire-extinguisher" /> Crash Recovery</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: The Problem — 3-Layer Defect ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-triangle-exclamation" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Problem: 3-Layer Verify Defect</div>
                  <div className={styles.sectionSubtitle}>
                    Why a case that navigated to the wrong page kept running for 3 minutes
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-clock-rotate-left" style={{ marginRight: 8, color: '#f5222d' }} />
                  Real-World Incident — Case <code>7235394d</code>
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginTop: 0 }}>
                    A case targeting <em>"Click Group =&gt; New group"</em> on
                    <code>intune.microsoft.com</code> silently drifted to
                    <code>policyAnalyticsReport</code>. Without verify, the orchestrator
                    kept pushing next steps onto the wrong page, burning 60s timeouts each.
                  </p>
                  <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffd666', padding: 16, borderRadius: 8, overflowX: 'auto', marginTop: 12 }}>
                    <pre style={{ margin: 0 }}>{`23:14:52  login OK  →  https://intune.microsoft.com/#home
23:16:11  Step1 click "Group=>New group"
          ⚠ URL DRIFT  →  .../policyAnalyticsReport   ← WRONG PAGE!
23:16:12  audit_dom  →  verify_result = { ok: True }   ← SHOULD HAVE BLOCKED
23:16:15  Step2 "Enter Group Name"  →  locator_failed (60s wasted)
23:16:20  Step3 "Click No members"  →  error (60s wasted)
23:17:20  case FAILED — 2 minutes wasted on a wrong page`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-bug ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Root Cause: Three Compounding Defects</div>
                  The verify mechanism failed at <strong>three independent layers</strong>. Each
                  layer alone was insufficient; together they formed a silent bypass that let
                  wrong-page executions slip through.
                  <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#fff1f0', color: '#a8071a', padding: 12, borderRadius: 6, marginTop: 10 }}>
{`L1  audit_dom    →  only collected DOM, never validated URL or semantics
L2  Orchestrator →  no verify gate between steps (just "passed?" check)
L3  step.Action  →  not threaded into verify (no expected URL either)`}
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 2: Architecture Overview ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Verify Engine Architecture</div>
                  <div className={styles.sectionSubtitle}>
                    Four-layer pipeline: probe → verify → gate → recover
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.55, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────────────┐
│  LAYER 1: PROBE — audit_dom (Python, MCP Server)                    │
│  ├─ Collects page_info { url, title }                               │
│  ├─ Counts selectors { input, button, table, ... }                 │
│  └─ Persists snapshot to DB via POST /api/auditdom/record           │
└────────────────────────────┬────────────────────────────────────────┘
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│  LAYER 2: VERIFY — _verify_audit_summary() (Python)                 │
│  4-rule priority cascade:                                           │
│   1. execute_result.status != success          → execute_failed     │
│   2. expected_url_substring set & not in URL    → url_mismatch      │
│   3. step_action heuristic fails                → url_action_mismatch│
│   4. all selectors == 0                         → empty_dom         │
│   else                                          → ok=true           │
└────────────────────────────┬────────────────────────────────────────┘
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│  LAYER 3: GATE — OrchestratorStepExecutor.McpVerifyPage() (C#)      │
│  ├─ Called AFTER every successful execute_script                     │
│  ├─ Reads verify_result.ok from MCP response                         │
│  ├─ ok=False  → step.resultStatus = failed, STOP case               │
│  └─ ok=True   → continue to next step                                │
└────────────────────────────┬────────────────────────────────────────┘
                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│  LAYER 4: RECOVER — Playwright Driver Crash Recovery                │
│  ├─ _ensure_playwright_ready()  → real driver ping (executable_path) │
│  ├─ _create_session()           → launch retry once on failure       │
│  └─ login_to_site() exception   → reset Playwright on Conn closed   │
└─────────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key Insight: Defense in Depth</div>
                  No single layer is sufficient. <code>expected_url_substring</code> requires
                  test-case metadata that may not exist. Heuristic URL action matching handles
                  the common case (drift to <code>Report</code>/<code>Analytics</code> pages)
                  without any case definition extension. The driver crash layer protects
                  against the silent failure mode where <em>everything</em> looks healthy but
                  the browser is already dead.
                </div>
              </div>
            </div>

            {/* ─── Section 3: audit_dom Verify Rules ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-list-check" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>audit_dom Verify Rules — 4-Rule Priority Cascade</div>
                  <div className={styles.sectionSubtitle}>
                    Strict priority order — first match wins, no fallthrough
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Rule</th>
                      <th>Trigger</th>
                      <th>verify_result</th>
                      <th>Purpose</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td><code>execute_failed</code></td>
                      <td><code>result.status != "success"</code></td>
                      <td><code>{`{ ok: False, reason: "execute_failed: ..." }`}</code></td>
                      <td>Probe script itself crashed (e.g. browser died mid-probe)</td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td><code>url_mismatch</code></td>
                      <td><code>expected_url_substring</code> set & not in URL</td>
                      <td><code>{`{ ok: False, reason: "url_mismatch", current_url }`}</code></td>
                      <td>Case-definition-driven URL assertion (requires metadata)</td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td><code>url_action_mismatch</code></td>
                      <td>Heuristic check fails (see Section 4)</td>
                      <td><code>{`{ ok: False, reason: "url_action_mismatch", ... }`}</code></td>
                      <td><strong>NEW</strong> — catches drift without case metadata</td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td><code>empty_dom</code></td>
                      <td>All <code>selectors</code> counts = 0</td>
                      <td><code>{`{ ok: False, reason: "empty_dom", current_url }`}</code></td>
                      <td>Landed on a blank/error page</td>
                    </tr>
                    <tr>
                      <td><strong>—</strong></td>
                      <td><code>verified</code></td>
                      <td>None of the above matched</td>
                      <td><code>{`{ ok: True, reason: "verified", current_url }`}</code></td>
                      <td>Page looks healthy, continue</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why Priority Order Matters</div>
                  <code>execute_failed</code> must come <strong>before</strong> URL checks —
                  if the browser died, the URL field is empty/stale and would falsely trigger
                  <code>url_mismatch</code>, masking the real cause. Similarly,
                  <code>url_mismatch</code> (explicit assertion) takes priority over the
                  heuristic <code>url_action_mismatch</code> — explicit contracts always win.
                </div>
              </div>
            </div>

            {/* ─── Section 4: Heuristic URL Action Mismatch ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-wand-magic-sparkles" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Heuristic URL Action Mismatch — The Drift Catcher</div>
                  <div className={styles.sectionSubtitle}>
                    Catches wrong-page drift using only step.Action — no case metadata needed
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-diagram-project" style={{ marginRight: 8, color: '#d48806' }} />
                  Decision Flow
                </div>
                <div className={styles.cardBody}>
                  <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#fff7e6', color: '#874d00', padding: 16, borderRadius: 8, overflowX: 'auto' }}>
                    <pre style={{ margin: 0 }}>{`INPUT:  step_action = "Click Group=>New group"
        current_url = "https://intune.microsoft.com/.../policyAnalyticsReport"

STEP 1  Whitelist check
        Does action contain a report-viewing verb?
        (check whether, verify the value, view report, export report, ...)
        YES → return None (OK, allow)
        NO  → continue

STEP 2  Form-action classification
        Does action contain a form/list verb?
        (click, enter, fill, select, create, new, add, edit, ...)
        YES → is_form_action = True

STEP 3  Report-URL classification
        Does URL path contain a report keyword?
        (report, analytics, policyanalytics, exportview, ...)
        YES → is_report_url = True

STEP 4  Conflict detection
        if is_form_action AND is_report_url:
            Does action itself mention "report"?
            YES → allow (e.g. "Click Create report" → report URL is correct)
            NO  → return "url_action_mismatch"  ← BLOCK!

OUTPUT: "url_action_mismatch"
        → verify_result.ok = False
        → Orchestrator stops the case`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-table" style={{ marginRight: 8, color: '#d48806' }} />
                  Keyword Reference Tables
                </div>
                <div className={styles.cardBody}>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Category</th>
                        <th>Keywords (case-insensitive)</th>
                        <th>Role</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><strong>Report URL Keywords</strong></td>
                        <td><code>report</code>, <code>analytics</code>, <code>policyanalytics</code>, <code>exportview</code>, <code>reportview</code></td>
                        <td>Flags URL as a "report destination"</td>
                      </tr>
                      <tr>
                        <td><strong>Form/List Verbs</strong></td>
                        <td><code>click</code>, <code>enter</code>, <code>fill</code>, <code>select</code>, <code>create</code>, <code>new</code>, <code>add</code>, <code>edit</code>, <code>modify</code>, <code>update</code>, <code>search</code></td>
                        <td>Flags action as "should land on a form/list page"</td>
                      </tr>
                      <tr>
                        <td><strong>Report-Viewing Whitelist</strong></td>
                        <td><code>view report</code>, <code>export report</code>, <code>check whether</code>, <code>verify the value</code>, <code>verify that</code>, <code>make sure all</code>, <code>check all</code>, <code>check the policy</code></td>
                        <td>Allows action → report URL (intentional)</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why Heuristics, Not Hard Assertions</div>
                  Hard URL assertions need per-step ExpectedUrl metadata, which requires UI/test
                  redesign. The heuristic layer gives <strong>80% of the value with zero
                  metadata cost</strong>: it only blocks the obvious failure mode (form-action
                  lands on report page). False positives are minimized via the whitelist (e.g.
                  <code>"Check whether all security policy assignments are successful"</code>
                  is allowed on <code>policyAnalyticsReport</code> — that's the page it's
                  supposed to be on).
                </div>
              </div>
            </div>

            {/* ─── Section 5: P1 VerifyGate in Orchestrator ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-door-closed" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>P1 VerifyGate — Orchestrator Integration</div>
                  <div className={styles.sectionSubtitle}>
                    How the C# backend calls audit_dom and gates step execution
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code-branch" style={{ marginRight: 8, color: '#6b21b0' }} />
                  Call Chain
                </div>
                <div className={styles.cardBody}>
                  <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.7, background: '#0a1a2f', color: '#95de64', padding: 16, borderRadius: 8, overflowX: 'auto' }}>
                    <pre style={{ margin: 0 }}>{`OrchestratorStepExecutor.ExecuteStepAsync()
  │
  ├─ execute_script (step N)
  │     ↓
  │   result.status == "success"?
  │     YES → continue to VerifyGate
  │     NO  → step failed, exit
  │
  ├─ McpService.McpVerifyPage(
  │       runGuid,
  │       expectedUrlSubstring: null,    // ← P1.0: future case-definition extension
  │       project: "pid_<projectId>",
  │       pageKey:  "step_<N>_<action>",
  │       stepIndex: N,
  │       stepAction: step.Action         // ← P3-fix: drives heuristic check
  │   )
  │     ↓
  │   POST /mcp/audit_dom
  │     ↓
  │   Python: audit_dom()
  │     ├─ collects page_info + selectors
  │     ├─ _verify_audit_summary(result, expected_url, step_action)
  │     │     ↓ 4-rule cascade (see Section 3)
  │     └─ returns { verify_result: { ok, reason, current_url } }
  │     ↓
  ├─ Read verify_result.ok
  │     ok=True  → step.resultStatus = "passed", continue to next step
  │     ok=False → step.resultStatus = "failed",
  │               step.errorMessage = verify_result.reason,
  │               BREAK out of step loop  ← STOP case`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why "After Success" Not "Before"</div>
                  The verify gate runs <strong>after</strong> execute_script reports success.
                  Pre-step verification would block legitimate actions like
                  <code>wait_for_selector</code> on a not-yet-loaded page. Post-step
                  verification answers the right question: "did this step leave the browser
                  in the state we expected?"
                </div>
              </div>
            </div>

            {/* ─── Section 6: Driver Crash Recovery ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-fire-extinguisher" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Playwright Driver Crash Recovery</div>
                  <div className={styles.sectionSubtitle}>
                    Three-layer defense against silent driver death
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-skull-crossbones" style={{ marginRight: 8, color: '#f5222d' }} />
                  The Silent Killer
                </div>
                <div className={styles.cardBody}>
                  <p style={{ marginTop: 0 }}>
                    On <code>intune.microsoft.com</code> SPA, Chrome occasionally crashes
                    after long-running operations. When Chrome dies, the Playwright driver
                    process dies with it. The old <code>_ensure_playwright_ready()</code>
                    only checked <code>self.playwright.chromium</code> — a property access
                    that does <strong>NOT</strong> actually talk to the driver. Every
                    subsequent case then failed with <code>Connection closed while reading
                    from the driver</code>, with no way to recover.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-layer-group" style={{ marginRight: 8, color: '#f5222d' }} />
                  Three-Layer Defense
                </div>
                <div className={styles.cardBody}>
                  <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#fff1f0', color: '#a8071a', padding: 16, borderRadius: 8, overflowX: 'auto' }}>
                    <pre style={{ margin: 0 }}>{`LAYER 1: _ensure_playwright_ready()   ← proactive health check
  Before each session creation:
  try:
      _ = self.playwright.chromium.executable_path   ← REAL IPC PING
  except:
      _reset_playwright_unlocked()                    ← rebuild driver

LAYER 2: _create_session()            ← defensive launch retry
  try:
      browser = await chromium.launch(...)
  except Exception:
      _reset_playwright_unlocked()                    ← force reset
      browser = await chromium.launch(...)            ← retry once

LAYER 3: login_to_site() exception    ← reactive recovery
  catch Exception as e:
      if "Connection closed" in str(e) or "TargetClosedError" in str(e):
          _reset_playwright()                         ← recover for next case`}</pre>
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why <code>executable_path</code> Not <code>.chromium</code></div>
                  Accessing <code>self.playwright.chromium</code> only reads a Python attribute —
                  no IPC happens. Accessing <code>chromium.executable_path</code> forces a
                  real round-trip to the driver process. If the driver is dead, this raises
                  <code>ConnectionError</code>, which we catch and trigger reset. This is the
                  difference between <em>"looks healthy"</em> and <em>"is healthy"</em>.
                </div>
              </div>
            </div>

            {/* ─── Section 7: Real-World Case Replay ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-play" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Real-World Case Replay — <code>7235394d</code></div>
                  <div className={styles.sectionSubtitle}>
                    How the verify engine should handle the original incident
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-clock-rotate-left" style={{ marginRight: 8, color: '#0066ff' }} />
                  Before vs After
                </div>
                <div className={styles.cardBody}>
                  <div className={styles.timeline}>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotError}`} />
                      <div className={styles.timelineLabel}>BEFORE — without verify engine</div>
                      <div className={styles.timelineContent}>
                        <strong>23:14:52</strong> login OK<br />
                        <strong>23:16:11</strong> Step1 click "Group=&gt;New group" → URL drifts to <code>policyAnalyticsReport</code> — <span style={{ color: '#f5222d' }}>NOT DETECTED</span><br />
                        <strong>23:16:15</strong> Step2 "Enter Group Name" → <code>locator_failed</code> (60s wasted)<br />
                        <strong>23:16:20</strong> Step3 "Click No members" → <code>error</code> (60s wasted)<br />
                        <strong>23:17:20</strong> case FAILED — <span style={{ color: '#f5222d' }}>2 minutes lost</span>
                      </div>
                    </div>
                    <div className={styles.timelineItem}>
                      <div className={`${styles.timelineDot} ${styles.timelineDotSuccess}`} />
                      <div className={styles.timelineLabel}>AFTER — with verify engine</div>
                      <div className={styles.timelineContent}>
                        <strong>23:14:52</strong> login OK<br />
                        <strong>23:16:11</strong> Step1 click "Group=&gt;New group" → URL drifts to <code>policyAnalyticsReport</code><br />
                        <strong>23:16:12</strong> audit_dom verify: action="Click Group=&gt;New group", URL contains "policyanalytics" → <code>url_action_mismatch</code> — <span style={{ color: '#00a63e' }}>BLOCKED</span><br />
                        <strong>23:16:12</strong> Orchestrator: <code>verify_result.ok=False</code> → step.resultStatus=failed → STOP case<br />
                        <strong>23:16:12</strong> case FAILED in <span style={{ color: '#00a63e' }}>~20s with clear root cause</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-chart-line ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Impact — 6× Faster Failure Detection</div>
                  Wrong-page cases now fail in <strong>~20 seconds</strong> (login + Step1 +
                  audit_dom) instead of <strong>~2 minutes</strong> (login + Step1 + Step2 + Step3
                  each timing out at 60s). That's a <strong>6× speedup</strong> in failure
                  detection, plus the case log immediately points to
                  <code>url_action_mismatch</code> as the root cause — no more archaeology.
                </div>
              </div>
            </div>

            {/* ─── Section 8: Best Practices ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-book" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Best Practices</div>
                  <div className={styles.sectionSubtitle}>
                    Hard-won lessons from real incidents
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <ol style={{ marginLeft: 20, lineHeight: 2 }}>
                  <li><strong>Always verify after execute_script</strong> — Never assume a step succeeded just because no exception was thrown. URL drift is silent.</li>
                  <li><strong>Thread step.Action into verify</strong> — Even without ExpectedUrl metadata, the step description is a powerful signal for heuristic matching.</li>
                  <li><strong>Use whitelist for report-viewing verbs</strong> — <code>"Check whether..."</code> on a report URL is correct behavior, not drift. Don't false-positive.</li>
                  <li><strong>Real driver ping, not property access</strong> — <code>chromium.executable_path</code> forces IPC; <code>.chromium</code> does not. Always ping the driver, not the proxy.</li>
                  <li><strong>Reset Playwright on Connection closed</strong> — Don't try to retry on a dead driver. Reset first, then retry.</li>
                  <li><strong>Priority order matters</strong> — <code>execute_failed</code> before URL checks; explicit <code>url_mismatch</code> before heuristic <code>url_action_mismatch</code>.</li>
                  <li><strong>Persist audit data to DB</strong> — Every audit_dom call should POST to <code>/api/auditdom/record</code>. Future analysis depends on historical data.</li>
                  <li><strong>Unit test the heuristics</strong> — The 22-test suite covers the case 7235394d scenarios exactly. Add new tests when new drift patterns appear.</li>
                </ol>
              </div>

              <div className={styles.guideFooter}>
                Probe Verify Engine — audit_dom + Heuristic URL Gate + Crash Recovery &middot; 29 Unit Tests &middot; 3 Expert Reviews &middot; Centific 2026
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 10: LMSL — Live Memory Semantic Layer
       *  AI Agent 长记忆：失败 DOM 快照 → DB 存储 → 下次路由注入 → 自愈闭环
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'lmsl-memory' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-brain" /> LMSL · Live Memory Semantic Layer
              </div>
              <h1>Live Memory Semantic Layer<br />失败记忆 → 路由自愈闭环</h1>
              <p className={styles.heroDesc}>
                LMSL 是 AI Agent 的<strong>长记忆层</strong>。当 LLM 路由出错（如把 Modal 按钮误判为 Form 按钮），
                失败时的 DOM 快照被采集并写入 <code>AuditDomRecordEntity</code> 表。
                下一次执行同一步骤时，LLM 路由器会读取这份"语义记忆"，看到页面真实存在
                <code>.ant-modal-wrap</code>，从而把 Confirm 按钮正确路由到 <strong>Modal Executor</strong>。
                <br />
                <strong>核心区别于传统离线语义层</strong>：全部业务语义、指标、实体、知识库常驻内存，
                实时流式更新，无 T+1 快照延迟。每次失败立即成为下次成功的养料。
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-07-01</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> Architecture Team</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-database" /> AuditDomRecordEntity</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-recycle" /> Self-Healing Loop</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Why LMSL — The Routing Blind Spot ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why LMSL — The Routing Blind Spot</div>
                  <div className={styles.sectionSubtitle}>LLM 路由器"失忆"问题：每次 run 都是第一次</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                  <strong>问题场景</strong>：Step 9 "点击 Confirm 按钮" 失败，因为 LLM 把 Confirm 路由到
                  <code>context: "form"</code>，但 Confirm 实际在 <code>.ant-modal-footer</code> 里。
                  FormExecutor 在 <code>&lt;form&gt;</code> 容器内找按钮，永远找不到。
                </p>
                <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8, marginTop: 8 }}>
                  <strong>根因</strong>：LLM 路由器每次执行都是"失忆"的 —— 它不知道当前页面有 Modal。
                  即使上一次 run 已经失败过，下一次 run 的 LLM 仍然会犯同样的错误。
                  传统方案靠人工改 prompt 或硬编码规则，无法自愈。
                </p>
                <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                  <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>LMSL 的核心思想</div>
                    让 AI Agent 拥有<strong>长期记忆</strong>。失败时的 DOM 结构被采集存储，
                    下次路由时注入到 LLM prompt，让 LLM "看到"上次的页面结构，从而做出正确决策。
                    这是 AI Agent 赛道的<strong>智能体长记忆</strong>模式 —— 实时业务上下文检索，
                    非 T+1 离线快照。
                  </div>
                </div>
              </div>
            </div>

            {/* ─── Section 2: The Closed Loop ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-sync-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Closed Loop — 写入 → 存储 → 读取 → 自愈</div>
                  <div className={styles.sectionSubtitle}>4 步闭环，失败成为下次成功的养料</div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto' }}>
                  <pre style={{ margin: 0 }}>{`┌─────────────────────────────────────────────────────────────────────┐
│  ① 失败采集 (Probe)                                                 │
│  Step 9 failed → audit_dom 采集 DOM 快照                            │
│  JS 扫描 .ant-modal-wrap / .el-dialog / .ant-drawer-content          │
│  → summary = { page_info, modals:[...], forms:[...], tables:[...] }  │
└──────────────────────────┬──────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│  ② DB 存储 (AuditDomRecordEntity)                                   │
│  POST /api/auditdom/record                                          │
│  { Project, PageKey: "step_<MD5(Action)>", Category: "page",        │
│    PageUrl, UrlHash, SnapshotJson, CapturedAt }                     │
│  PageKey 用 step.Action 的 MD5，跨 run 稳定匹配                      │
└──────────────────────────┬──────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│  ③ 记忆读取 (BuildSemanticMemoryJsonAsync)                          │
│  下次 run 同一 step → LLM 路由前查询 AuditDomRecordBLL.GetLatestAsync│
│  按 Project + PageKey 查到上次的 SnapshotJson                       │
│  提取 modals / forms / tables / buttons 关键语义                     │
└──────────────────────────┬──────────────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│  ④ 路由自愈 (BuildUserPrompt 注入)                                  │
│  语义记忆注入 LLM prompt:                                           │
│  "【LMSL 语义记忆】上次此步骤的 DOM: { modals: [...] }"             │
│  "【LMSL 路由规则】若有 modals + 通用按钮 → context = modal"        │
│  LLM 看到 modals 存在 → 路由 context: "modal" → ModalExecutor       │
│  ✓ Confirm 按钮在 .ant-modal-footer 内被找到 → passed               │
└─────────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>
            </div>

            {/* ─── Section 3: Architecture Components ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Architecture Components</div>
                  <div className={styles.sectionSubtitle}>写入端 / 存储层 / 读取端 / 注入端</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Layer</th>
                      <th>Component</th>
                      <th>File</th>
                      <th>Responsibility</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>① 采集</strong></td>
                      <td>audit_dom (Python)</td>
                      <td><code>playwright_tools.py</code></td>
                      <td>JS 扫描 DOM，采集 modals/forms/tables/buttons 结构</td>
                    </tr>
                    <tr>
                      <td><strong>② 写入</strong></td>
                      <td>_persist_audit_to_db</td>
                      <td><code>playwright_tools.py</code></td>
                      <td>POST /api/auditdom/record → AuditDomRecordBLL.TryInsertAsync</td>
                    </tr>
                    <tr>
                      <td><strong>② 存储</strong></td>
                      <td>AuditDomRecordEntity</td>
                      <td><code>AuditDomRecordEntity.cs</code></td>
                      <td>EF Core 实体，Table("AuditDomRecordEntity")，含 SnapshotJson</td>
                    </tr>
                    <tr>
                      <td><strong>③ 读取</strong></td>
                      <td>BuildSemanticMemoryJsonAsync</td>
                      <td><code>OrchestratorStepExecutor.cs</code></td>
                      <td>LLM 路由前查询 GetLatestAsync，提取 modals/forms/tables 摘要</td>
                    </tr>
                    <tr>
                      <td><strong>④ 注入</strong></td>
                      <td>BuildUserPrompt</td>
                      <td><code>OrchestratorToolRouter.cs</code></td>
                      <td>语义记忆 + 路由规则注入 LLM prompt，指导 context 决策</td>
                    </tr>
                    <tr>
                      <td><strong>Key</strong></td>
                      <td>BuildStableStepPageKey</td>
                      <td><code>OrchestratorStepExecutor.cs</code></td>
                      <td>MD5(step.Action) 前 8 位，跨 run 稳定匹配（去掉 StepNo）</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 4: vs Traditional Semantic Layer ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-balance-scale" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>LMSL vs Traditional Semantic Layer</div>
                  <div className={styles.sectionSubtitle}>实时流式更新 vs T+1 离线快照</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Dimension</th>
                      <th><i className="fas fa-brain" style={{ marginRight: 4 }} />LMSL (Live Memory)</th>
                      <th><i className="fas fa-database" style={{ marginRight: 4 }} />Traditional (Offline)</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>更新频率</strong></td>
                      <td>实时流式更新（每次失败立即写入）</td>
                      <td>T+1 批量快照（隔天才生效）</td>
                    </tr>
                    <tr>
                      <td><strong>数据来源</strong></td>
                      <td>Probe 主动采集 + 失败自动捕获</td>
                      <td>人工维护 / 定时爬取</td>
                    </tr>
                    <tr>
                      <td><strong>记忆维度</strong></td>
                      <td>按 step.Action 粒度（同一操作跨 run 积累）</td>
                      <td>按页面 URL 粒度（全局一份）</td>
                    </tr>
                    <tr>
                      <td><strong>检索方式</strong></td>
                      <td>GetLatestAsync(project, pageKey) 实时查 DB</td>
                      <td>预编译 YAML / 配置文件加载</td>
                    </tr>
                    <tr>
                      <td><strong>自愈能力</strong></td>
                      <td>✓ 失败 → 采集 → 下次路由自动修正</td>
                      <td>✗ 需人工分析失败 + 手动更新配置</td>
                    </tr>
                    <tr>
                      <td><strong>延迟</strong></td>
                      <td>0 延迟（下次 run 即生效）</td>
                      <td>T+1 延迟（隔天才能用）</td>
                    </tr>
                    <tr>
                      <td><strong>适用场景</strong></td>
                      <td>AI Agent 智能体长记忆、实时业务上下文</td>
                      <td>静态报表、BI 看板、离线分析</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 5: Real Example — Step 9 Confirm Button ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-flask" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Real Example — Step 9 "Click Confirm Button"</div>
                  <div className={styles.sectionSubtitle}>从失败到自愈的完整 2-run 闭环</div>
                </div>
              </div>

              <div className={styles.card}>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.8, background: '#fff3cd', color: '#856404', padding: 16, borderRadius: 8, marginBottom: 12 }}>
                  <strong>Run #1（失败 → 采集）</strong><br />
                  Step 9: "点击 Confirm 按钮"<br />
                  LLM 路由: context = "form" （❌ 错误，Confirm 在 modal 里）<br />
                  FormExecutor 在 &lt;form&gt; 找 Confirm → not found → failed<br />
                  失败触发 audit_dom → JS 扫描到 .ant-modal-wrap:visible<br />
                  → SnapshotJson 写入 modals 字段（含 .ant-modal-wrap 与按钮列表 Confirm/Cancel）<br />
                  → POST /api/auditdom/record → DB 写入成功
                </div>
                <div style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.8, background: '#d4edda', color: '#155724', padding: 16, borderRadius: 8 }}>
                  <strong>Run #2（读取 → 自愈）</strong><br />
                  Step 9: "点击 Confirm 按钮"（同一 step.Action）<br />
                  LLM 路由前: BuildSemanticMemoryJsonAsync(step.Action)<br />
                  → pageKey = "step_" + MD5("点击 Confirm 按钮")[:8]<br />
                  → GetLatestAsync("pid_123", "step_a1b2c3d4") → 命中 Run #1 的记录<br />
                  → 提取 modals 字段（含 .ant-modal-wrap，按钮 Confirm/Cancel）<br />
                  → 注入 LLM prompt: "【LMSL 语义记忆】modals 存在"<br />
                  LLM 看到 modals → context = "modal" （✓ 正确）<br />
                  ModalExecutor → _locate_modal + _locate_modal_button("Confirm")<br />
                  → 在 .ant-modal-footer 内找到 Confirm → click → passed ✓
                </div>
              </div>
            </div>

            {/* ─── Section 6: Strategic Value ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-trophy" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Strategic Value — AI Agent 长记忆赛道</div>
                  <div className={styles.sectionSubtitle}>从"每次都是第一次"到"越测越聪明"</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                  <i className={`fas fa-rocket ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>核心价值：越测越聪明的自愈系统</div>
                    传统自动化测试遇到失败就卡住，需要人工介入。LMSL 让系统<strong>从每次失败中学习</strong>：
                    失败的 DOM 被采集，下次路由自动修正。同一个 case，第一次可能失败，
                    但第二次、第三次会越来越准。这是 <strong>AI Agent 智能体长记忆</strong>模式在测试领域的落地。
                  </div>
                </div>
                <table className={styles.guideTable} style={{ marginTop: 12 }}>
                  <thead>
                    <tr>
                      <th>能力</th>
                      <th>无 LMSL</th>
                      <th>有 LMSL</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>路由准确性</strong></td>
                      <td>每次 run 独立决策，重复犯错</td>
                      <td>积累历史记忆，越测越准</td>
                    </tr>
                    <tr>
                      <td><strong>失败恢复</strong></td>
                      <td>人工分析 + 手动改 prompt/规则</td>
                      <td>自动采集 → 下次自愈</td>
                    </tr>
                    <tr>
                      <td><strong>页面变更适应</strong></td>
                      <td>页面改版 → 大面积失败</td>
                      <td>失败 → 采集新 DOM → 下次适配</td>
                    </tr>
                    <tr>
                      <td><strong>知识沉淀</strong></td>
                      <td>无（每次从零开始）</td>
                      <td>AuditDom 表持续积累项目语义</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.guideFooter}>
                LMSL — Live Memory Semantic Layer &middot; AuditDomRecordEntity &middot; 自愈闭环 &middot; Centific 2026
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 11: NVR & Cascade Detection
       *  Navigation Verification Rule + 级联失败检测，根因定位
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'nvr-cascade' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-route" /> NVR · Navigation Verification Rule
              </div>
              <h1>NVR + Cascade Detection<br />导航验证 + 级联失败根因定位</h1>
              <p className={styles.heroDesc}>
                <strong>NVR (Navigation Verification Rule)</strong> 解决"点击按钮看似成功但 URL 未变"的假通过问题。
                当按钮预期跳转新页面（如 <code>CREATE NEW</code>），MCP 模板在 click 后检查 URL 变化，
                若未变则返回 <code>status=warning</code>，C# 端检测后触发<strong>自动重试</strong>。
                <br />
                <strong>Cascade Detection</strong> 解决级联失败污染 Gap 统计问题。当 Step N-1 NVR warning 未解决，
                下游 Step N/Step N+1 在错误页面失败 → 标记为 <code>IsCascadedFailure=true</code>，
                <strong>不计入 OccurrenceCount 聚合</strong>，<code>RootStepNo</code> 指向真正根因步骤（Step N-1）。
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-07-04</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> Architecture Team</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-database" /> ProjectIntentHintOverride</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-route" /> NVR Pipeline</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: Why NVR — The False-Pass Problem ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why NVR — The False-Pass Problem</div>
                  <div className={styles.sectionSubtitle}>点击 button 返回 passed 但 URL 未变 → 假通过</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <p><strong>问题场景</strong>：OneForma 项目"CREATE NEW"按钮应跳转到新建表单页（URL 变化），</p>
                <ul>
                  <li>LLM 生成 <code>click button</code> 脚本，click 操作本身<strong>成功返回</strong>（无异常）</li>
                  <li>但实际页面未跳转（如按钮被覆盖层拦截、SPA 路由异常、按钮 click handler 失败）</li>
                  <li>下游步骤在<strong>错误页面</strong>失败，错误 DOM 快照污染 CapabilityGap 统计</li>
                </ul>

                <h4>症状示例</h4>
                <pre>{`Step2: Click button "CREATE NEW" → status=passed (假通过)
Step3: Fill input "Project Name" → status=failed (元素不存在，因为在 list 页而非 create 页)
Step4: Click button "Save" → status=failed (元素不存在)
→ Gap 统计：Step3/Step4 失败被聚合 → 错误根因被误判为 "input 找不到"
→ 实际根因：Step2 假通过（URL 未变）`}</pre>
              </div>
            </div>

            {/* ─── Section 2: NVR Architecture ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>NVR Architecture — 三层配置 + 联动重试</div>
                  <div className={styles.sectionSubtitle}>ProjectIntentHintOverride → IntentHint.wait_navigation → MCP 模板 NVR 验证 → C# 重试</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <h4>1. 项目级配置：ProjectIntentHintOverride</h4>
                <p>项目特性隔离，避免在共通 Prompt 中硬编码项目按钮规则。表结构：</p>
                <pre>{`CREATE TABLE [ProjectIntentHintOverride] (
    [Id] bigint PRIMARY KEY,
    [ProjectId] bigint NOT NULL,
    [Pattern] nvarchar(500),        -- glob 模式匹配 step.Action
    [OverrideContext] nvarchar(50),  -- 覆写 IntentHint.context
    [OverrideTargetType] nvarchar(50),
    [OverrideWaitNavigation] bit,    -- P1-NVR: 覆写 post_action.wait_navigation
    [Priority] int DEFAULT 0,
    [Enabled] bit DEFAULT 1,
    [Description] nvarchar(500)
);`}</pre>

                <p><strong>OneForma 项目配置示例</strong>（ProjectId=1001，10 条规则）：</p>
                <pre>{`INSERT INTO ProjectIntentHintOverride (Id, ProjectId, Pattern, OverrideWaitNavigation, Priority, Enabled, Description)
VALUES
  (NEWID(), 1001, '*CREATE NEW*', 1, 100, 1, 'NVR: Create button → new form page'),
  (NEWID(), 1001, '*ADD NEW*',    1, 100, 1, 'NVR: Add button → new form page'),
  (NEWID(), 1001, '*NEW +*',      1, 100, 1, 'NVR: New + button → new form page'),
  (NEWID(), 1001, '*NEW PROJECT*',1, 100, 1, 'NVR: New project → new form page'),
  (NEWID(), 1001, '*新建*',        1, 100, 1, 'NVR: 中文新建'),
  (NEWID(), 1001, '*创建*',        1, 100, 1, 'NVR: 中文创建');`}</pre>

                <h4>2. C# 端覆写：ApplyOverridesAsync → InjectWaitNavigationFromHint</h4>
                <p>调用时机：<code>Phase1_Standardize</code> 阶段（LLM 标准化后、router 前）</p>
                <pre>{`OrchestratorPhaseExecutor
  └─ Phase1_Standardize
      └─ ApplyOverridesAsync(step, projectId)  ← 查表覆写 IntentHint.wait_navigation
          └─ ProjectIntentHintOverrideBLL.ApplyOverride
              └─ if rule.OverrideWaitNavigation.HasValue:
                    jobj["wait_navigation"] = rule.OverrideWaitNavigation.Value
                    changed = true

OrchestratorStepExecutor
  └─ InjectWaitNavigationFromHint(arguments, step)  ← 注入到 LLM 调用参数
      └─ 仅对 action="click" 注入 post_action.wait_navigation
      └─ wait_navigation=true 时清除互斥的 wait_load=true`}</pre>

                <h4>3. MCP 模板 NVR 验证：_click_with_spa_wait</h4>
                <p>位置：<code>projects/&lt;project&gt;/templates/page_template.py.tpl</code></p>
                <pre>{`async def _click_with_spa_wait(el, wait_navigation):
    _url_before = page.url
    _pages_before = len(page.context.pages)
    # 1. 三段式 click（standard → force → JS dispatch）
    # 2. wait_navigation=true 时进入 NVR 验证：
    #    a. 0.3s sleep 后查 URL（短超时 fast-path）
    #    b. wait_for_url 事件驱动等待（max 3s）
    #    c. hover-retry + wait_for_url（max 1.5s）
    #    d. SPA DOM 变化检测（networkidle 3s + DOM 长度差 > 100）
    # 3. 返回 {"ok": True, "changed": _url_changed, "retried": _retried, ...}

# 调用方：
if _nav_r["ok"] and not _nav_r["changed"] and _wait_nav:
    return {"status": "warning", "error": "Click succeeded but URL did not change",
            "nav_transition": _nav_r}`}</pre>

                <h4>4. C# 端重试：isNoNavigationWarning</h4>
                <pre>{`OrchestratorStepExecutor
  └─ resultStatus == "warning" && errorMsg.Contains("URL did not change")
      └─ isNoNavigationWarning = true
          ├─ 重试前检查：URL 是否已变化（异步导航可能延迟）
          │   └─ currentUrl != url_before → success (skip retry)
          └─ 触发 AutoHeal 重试：LLM 重新生成脚本 + audit_dom 诊断
              └─ P9-CascadeDetect: 同时记录 LastNavWarningStepNo/url_before
                  供下游失败时级联回溯`}</pre>
              </div>
            </div>

            {/* ─── Section 3: Performance Optimization ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-bolt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Performance Optimization — 最坏路径从 18s → 9s</div>
                  <div className={styles.sectionSubtitle}>NVR 验证性能最大化的关键：缩短超时 + 快速路径优先</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <p><strong>性能优化原则</strong>：正常路径（URL 立即变化）&lt; 1s，最坏路径（hover-retry + 全部超时）控制在 9s 以内。</p>

                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 12 }}>
                  <thead>
                    <tr style={{ background: '#f5f7fa' }}>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>阶段</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>原超时</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>优化后</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>说明</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>a. fast-path sleep</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>0.5s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>0.3s</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>SPA 跳转通常 &lt; 300ms</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>b. wait_for_url 事件等待</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>6s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>3s</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>创建类按钮跳转 &lt; 1s</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>c. hover-retry sleep</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>0.5s + 0.3s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>0.3s + 0.2s</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>仅 last-resort 时触发</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>d. hover-retry wait_for_url</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>3s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>1.5s</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>够 SPA 响应</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>e. networkidle 等待</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>5s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>3s</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>URL 已变后的稳定等待</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>f. SPA DOM 检测 networkidle</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>3s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>删除</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>直接 DOM 长度差，无需等 networkidle</td>
                    </tr>
                    <tr style={{ background: '#fef0f0' }}>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>最坏路径总和</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>~18s</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>~9s</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>正常路径 &lt; 1s（不受影响）</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 4: Cascade Detection ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-link" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Cascade Detection — 级联失败不污染 Gap 统计</div>
                  <div className={styles.sectionSubtitle}>Step N-1 假通过 → Step N/Step N+1 级联失败 → 不计入统计</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <h4>问题：级联失败污染 CapabilityGap 统计</h4>
                <p>没有级联检测时，Step2 假通过导致 Step3/Step4 失败会被聚合统计，让真正的根因被埋没。</p>

                <h4>解决：CaseExecutionContext 追踪 + 三条件检测</h4>
                <p><strong>CaseExecutionContext 新增字段</strong>：</p>
                <pre>{`internal class CaseExecutionContext
{
    public int? LastNavWarningStepNo { get; set; }      // 最近 NVR warning 步骤号
    public string LastNavWarningUrlBefore { get; set; } // NVR warning 时的 URL
}`}</pre>

                <p><strong>NVR warning 出现时设置</strong>（OrchestratorStepExecutor）：</p>
                <pre>{`if (isNoNavigationWarning)
{
    _caseContext.LastNavWarningStepNo = step.StepNo;
    _caseContext.LastNavWarningUrlBefore =
        execResult["nav_transition"]?["url_before"]?.ToString()
        ?? _caseContext.CurrentUrl;
}`}</pre>

                <p><strong>三条件级联检测</strong>（在 ReportBuilderFailureAsync 调用前）：</p>
                <pre>{`bool isCascaded = false;
int? rootStepNo = step.StepNo;

if (_caseContext.LastNavWarningStepNo.HasValue
    && _caseContext.LastNavWarningStepNo.Value < step.StepNo     // ① warning 来自前序步骤
    && !string.IsNullOrEmpty(_caseContext.LastNavWarningUrlBefore)
    && !string.IsNullOrEmpty(gapPageUrl)
    && string.Equals(gapPageUrl, _caseContext.LastNavWarningUrlBefore,
        StringComparison.OrdinalIgnoreCase))                      // ②③ URL 仍未变
{
    isCascaded = true;
    rootStepNo = _caseContext.LastNavWarningStepNo.Value;        // 根因指向 NVR warning 步骤
}`}</pre>

                <h4>CapabilityGap 表新增字段</h4>
                <pre>{`ALTER TABLE [CapabilityGapEntity] ADD
    [IsCascadedFailure] bit NOT NULL DEFAULT 0,  -- 级联失败标记
    [RootStepNo] int NULL,                       -- 真正根因步骤号
    [StepNo] int NULL;                           -- 本步骤号`}</pre>

                <h4>ReportBuilderFailureAsync 行为分支</h4>
                <pre>{`if (isCascadedFailure)
{
    // 级联失败：仅插入记录，不参与 upsert 聚合（不累加 OccurrenceCount）
    await _service.InsertAsync(entity);
    return "cascaded-failure recorded (NOT counted)";
}

// 独立失败：正常 upsert，OccurrenceCount++ 并触发阈值告警
await _service.UpsertAsync(entity);`}</pre>
              </div>
            </div>

            {/* ─── Section 5: Lifecycle & Clear Strategy ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-recycle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Lifecycle — NVR Warning 记录的设置与清除</div>
                  <div className={styles.sectionSubtitle}>链路恢复后立即清空，避免下游误判级联</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <h4>LastNavWarning 设置/清除时机</h4>
                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 12 }}>
                  <thead>
                    <tr style={{ background: '#f5f7fa' }}>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>事件</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>LastNavWarning</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>理由</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>NVR warning 出现</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>设置 stepNo + url_before</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>供下游失败时回溯</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>重试前 URL 已变化</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>清空</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>异步导航已解决，NVR 不再有效</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>步骤成功（UpdateOnStepPassed）</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>清空</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>链路恢复正常</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>步骤失败（非 NVR warning）</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>保留</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>等待级联检测后由统计逻辑处理</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 6: End-to-End Example ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-play-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>End-to-End Example — OneForma CREATE NEW 流程</div>
                  <div className={styles.sectionSubtitle}>完整链路：从规则配置到级联检测</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <pre>{`Test Case: OneForma 创建新项目
Step1: Navigate to "PROJECTS" menu           → passed
Step2: Click button "CREATE NEW"             → NVR warning (URL 未变)
Step3: Fill input "Project Name"             → failed (input 不存在)
Step4: Click button "Save"                   → failed (button 不存在)

─── NVR Pipeline 执行链路 ───

1. Phase1_Standardize (Step2)
   └─ ApplyOverridesAsync 查表 → Pattern="*CREATE NEW*" 命中
       └─ IntentHint.wait_navigation = true (OverrideWaitNavigation=1)

2. InjectWaitNavigationFromHint (Step2)
   └─ 注入 post_action.wait_navigation=true 到 LLM 调用参数

3. MCP 模板 _click_with_spa_wait (Step2)
   └─ click 成功，wait_navigation=true 进入 NVR 验证
       └─ URL 未变 → return {status: warning, error: "URL did not change"}
       └─ nav_transition: {ok: true, changed: false, url_before: "/projects"}

4. OrchestratorStepExecutor (Step2)
   └─ isNoNavigationWarning = true
       └─ CaseExecutionContext.LastNavWarningStepNo = 2
       └─ CaseExecutionContext.LastNavWarningUrlBefore = "/projects"
       └─ 重试前检查：currentUrl == "/projects" → 未变化 → 进入 AutoHeal 重试
       └─ AutoHeal 重试仍失败 → Step2 标记 warning → case 继续

5. Step3 执行失败
   └─ ReportBuilderFailureAsync 调用前检测级联：
       ① LastNavWarningStepNo=2 < StepNo=3 ✓
       ② LastNavWarningUrlBefore="/projects" 非空 ✓
       ③ gapPageUrl="/projects" == LastNavWarningUrlBefore ✓
   └─ isCascaded=true, rootStepNo=2
       └─ CapabilityGap 记录：IsCascadedFailure=1, StepNo=3, RootStepNo=2
       └─ 不参与 OccurrenceCount 聚合，不触发阈值告警
       └─ 日志：[P9-CascadeDetect] Cascaded failure detected

6. Step4 执行失败
   └─ 同样级联检测通过 → IsCascadedFailure=1, RootStepNo=2

─── 结果 ───
CapabilityGap 表：
  - 2 条级联失败记录（Step3/Step4，IsCascadedFailure=1, RootStepNo=2）
  - 0 条独立失败聚合（OccurrenceCount 不增加）
  - 真正根因（Step2 假通过）通过 RootStepNo=2 暴露给开发者
  - 前端雷达图不会被假通过导致的下游失败污染`}</pre>
              </div>
            </div>

            {/* ─── Section 7: Benefits ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-chart-line" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Benefits — NVR + Cascade 联合价值</div>
                  <div className={styles.sectionSubtitle}>从假通过检测到根因定位的完整闭环</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 12 }}>
                  <thead>
                    <tr style={{ background: '#f5f7fa' }}>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>维度</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>优化前</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>优化后</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>假通过检测</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>无（click 成功即 passed）</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>NVR 验证 URL 变化 + 自动重试</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>项目特性隔离</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>共通 Prompt 硬编码（污染所有项目）</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>ProjectIntentHintOverride 表级配置</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>性能（最坏路径）</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>~18s（多次 5-6s 超时）</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>~9s（正常路径 &lt; 1s）</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>Gap 统计准确性</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>级联失败聚合污染（错误根因）</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>级联失败不聚合，RootStepNo 暴露真根因</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>根因定位</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>需人工回查每步日志</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>RootStepNo 字段直接指向根因步骤</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><strong>前端体验</strong></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>雷达图被假通过级联污染</td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>仅显示真实根因，链路可追溯</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 8: File Locations ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-code" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>File Locations — 代码位置速查</div>
                  <div className={styles.sectionSubtitle}>NVR + Cascade Detection 涉及的所有文件</div>
                </div>
              </div>

              <div className={styles.sectionBody}>
                <h4>C# 后端</h4>
                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 12 }}>
                  <thead>
                    <tr style={{ background: '#f5f7fa' }}>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>文件</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>职责</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>ProjectIntentHintOverrideEntity.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>OverrideWaitNavigation 字段定义</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>ProjectIntentHintOverrideBLL.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>ApplyOverride 方法（覆写 wait_navigation）</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>OrchestratorPhaseExecutor.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>Phase1_Standardize 阶段调用 ApplyOverridesAsync</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>OrchestratorStepExecutor.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>
                        InjectWaitNavigationFromHint + isNoNavigationWarning + 级联检测 + ReportBuilderFailure
                      </td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>OrchestratorModels.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>CaseExecutionContext (LastNavWarningStepNo / UrlBefore)</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>CapabilityGapEntity.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>IsCascadedFailure / RootStepNo / StepNo 字段</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>CapabilityGapBLL.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>ReportBuilderFailureAsync（级联分支 + 独立分支）</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>CapabilityGapService.cs</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>InsertAsync（级联记录不聚合）+ UpsertAsync（独立记录聚合）</td>
                    </tr>
                  </tbody>
                </table>

                <h4>MCP Python 模板</h4>
                <table style={{ width: '100%', borderCollapse: 'collapse', marginTop: 12 }}>
                  <thead>
                    <tr style={{ background: '#f5f7fa' }}>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>文件</th>
                      <th style={{ padding: 8, border: '1px solid #e4e7ed', textAlign: 'left' }}>职责</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>projects/oneforma/templates/page_template.py.tpl</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>_click_with_spa_wait (OneForma)</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>projects/flow/templates/page_template.py.tpl</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>_click_with_spa_wait (Flow)</td>
                    </tr>
                    <tr>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}><code>projects/ups/templates/page_template.py.tpl</code></td>
                      <td style={{ padding: 8, border: '1px solid #e4e7ed' }}>_click_with_spa_wait (UPS)</td>
                    </tr>
                  </tbody>
                </table>

                <h4>数据库 Migration</h4>
                <ul>
                  <li><code>20260704090000_AddOverrideWaitNavigationToProjectIntentHintOverride.cs</code> — Override 表 + OverrideWaitNavigation 字段</li>
                  <li><code>20260704091000_AddCascadeDetectToCapabilityGap.cs</code> — CapabilityGap 表 + 3 个级联字段</li>
                </ul>
              </div>
            </div>

            <div className={styles.guideFooter}>
              NVR &amp; Cascade Detection &middot; ProjectIntentHintOverride &middot; CapabilityGap &middot; Centific 2026
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  Prefetch Pipeline — Layer1 Advance Parallel
       *  Spec: specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'prefetch-pipeline' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-bolt" /> Performance Optimization
              </div>
              <h1>Prefetch Pipeline<br />Layer1 提前并行</h1>
              <p className={styles.heroDesc}>
                <strong>方案 B</strong>：把 Layer1（LLM Tool Router 路由）从"Step N 完成后串行启动"
                改为"Step N 执行时并行启动"。Layer1 是纯 LLM HTTP 调用，不碰 browser session，
                通过 <code>IToolDefinitionProvider</code> 窄接口 DI 隔离，编译期保证 100% 不与
                Step N 的 MCP 执行竞争 browser。
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-07-05</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-users" /> 1 PM · 2 BA · Architecture Team</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-shield-alt" /> 4-Layer Defense</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-tachometer-alt" /> 12 步省 ~60s</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: 问题诊断 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-exclamation-triangle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>问题诊断 — 串行 Prefetch 启动浪费 5s/步</div>
                  <div className={styles.sectionSubtitle}>Step N 完成后才启动 N+1，但 N+1 需要 2-5s LLM 调用 → 经常 miss</div>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Step</th>
                      <th>Before（串行）</th>
                      <th>After（并行）</th>
                      <th>收益</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Layer1 hit</td>
                      <td>5s 等待 + 1s 执行 = <strong>6s</strong></td>
                      <td>0s 等待 + 0.5s 下载 + 1s 执行 = <strong>1.5s</strong></td>
                      <td><strong>4.5s</strong></td>
                    </tr>
                    <tr>
                      <td>Layer1 miss</td>
                      <td>5s 等待 + 2s LLM + 1s 执行 = <strong>8s</strong></td>
                      <td>0s 等待 + 2s LLM + 1s 执行 = <strong>3s</strong></td>
                      <td><strong>5s</strong></td>
                    </tr>
                    <tr>
                      <td colSpan={3}><strong>12 步 case 总节省</strong></td>
                      <td><strong>~60s（30%+）</strong></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* ─── Section 2: 4 层防御 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>4 层防御 — 100% 保证 Layer1 不碰 browser session</div>
                  <div className={styles.sectionSubtitle}>核心是层级 1 的 DI 隔离，编译期保证，零运行时开销</div>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <ol>
                  <li>
                    <strong>架构层（DI 隔离）⭐ 核心</strong>：提取窄接口 <code>IToolDefinitionProvider</code>，
                    只暴露 <code>GetToolDefinitionsAsync()</code>。<code>PrefetchLayer1Router</code> 类
                    <strong>不注入</strong> <code>OrchestratorMcpService</code>，物理上无法调用
                    <code>McpExecuteScript</code> / <code>McpGetPageHtml</code> / <code>McpLogin</code>。
                    未来开发者想加 <code>audit_dom</code>，编译器直接报错。
                  </li>
                  <li>
                    <strong>契约层</strong>：<code>OrchestratorStepExecutor</code> 的 Layer1 函数
                    只通过 <code>_layer1Router</code> 调用，不直接访问 <code>_mcpService</code>。
                  </li>
                  <li>
                    <strong>下载推迟</strong>：Layer1 只返回 <code>(toolName, args)</code>，
                    不下载脚本。下载推迟到 Step N+1 消费时（此时 Step N 已完成，无并发竞争）。
                    总时长不变（下载从并行变串行，但 0.5s HTTP 可忽略）。
                  </li>
                  <li>
                    <strong>取消机制</strong>：Step N 失败时 <code>_layer1Cts.Cancel()</code> +
                    <code>Dispose()</code>，Layer1 接 <code>ct</code> 参数立即返回，无残留 Task、无泄漏。
                  </li>
                </ol>
              </div>
            </div>

            {/* ─── Section 3: 执行流程 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-code-branch" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>执行流程 — 4 条路径全覆盖</div>
                  <div className={styles.sectionSubtitle}>正常 hit / miss→Layer2 兜底 / Step N 失败 / Layer1 异常</div>
                </div>
              </div>
              <div className={styles.sectionBody}>
                <pre>{`Step N 开始
├─ 启动 Layer1(N+1) [后台并行，仅 LLM 路由，不碰 browser]
│  └─ PrefetchLayer1Router.RouteAsync → (toolName, args, IsHit)
└─ await ExecuteSingleStepAsync(N) [前台，碰 browser]

Step N 完成 → await Layer1(N+1) [应已完成，2s 兜底]
  ├─ IsHit=true → 跳过 Layer2
  ├─ IsHit=false + 只读步骤 → 启动 Layer2 [串行，取当前 HTML]
  └─ IsHit=false + 非只读 → 不预取，Step N+1 正常生成

Step N+1 开始
  ├─ 消费 Layer1 hit → CallOneFormaToolAsync 下载脚本（串行，0.5s）
  ├─ 消费 Layer2 hit → 直接用预生成脚本
  └─ 全 miss → 正常生成（取 HTML + LLM）

Step N 失败 → _layer1Cts.Cancel() + Dispose() → abort 循环`}</pre>
                <p style={{ marginTop: 12 }}>
                  <strong>关键文件</strong>：
                  <code>IToolDefinitionProvider.cs</code>（窄接口）、
                  <code>PrefetchLayer1Router.cs</code>（路由器）、
                  <code>PrefetchLayer1Result.cs</code>（DTO）、
                  <code>OrchestratorStepExecutor.cs</code>（循环重排）、
                  <code>OrchestratorToolRouter.cs</code>（拆 Core + wrapper）。
                </p>
              </div>
            </div>

            <div className={styles.guideFooter}>
              Prefetch Layer1 Advance &middot; 方案 B &middot; 4-Layer Defense &middot; Centific 2026
            </div>
          </div>
        </>
      )}
      {/* ═══════════════════════════════════════════════════════════════════
       *  DOCUMENT 13: V6 / V7 — Surgical Cuts & Cross-Project Reuse Outlook
       *  V6 (COMPLETED): 9 surgical cuts for stability (P0-P9)
       *  V7 (NOT STARTED): Three-tier architecture for cross-project reuse
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'v6-v7-concepts' && (
        <>
          {/* Hero */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-layer-group" /> V6 / V7 Roadmap
              </div>
              <h1>V6 Surgical Cuts &amp; V7 Outlook<br />Stability First, Reuse Next</h1>
              <p className={styles.heroDesc}>
                <strong>V6</strong> delivered 9 surgical cuts (P0-P9) targeting stability, schema contract,
                and observability — all completed. <strong>V7</strong> is the outlook for a three-tier
                architecture enabling cross-project reuse (shared UI packs). V7 is not yet started and
                depends on V6 foundations.
              </p>
              <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-calendar" /> Updated 2026-07-20</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-check-circle" /> V6: 9/9 COMPLETED</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-hourglass-half" /> V7: NOT STARTED</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-layer-group" /> Three-Tier Architecture</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: V6 — 9 Surgical Cuts ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-scissors" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V6 — 9 Surgical Cuts for Stability (All COMPLETED)</div>
                  <div className={styles.sectionSubtitle}>Each cut is small, surgical, and independently verifiable — no big-bang refactors</div>
                </div>
              </div>

              <table className={styles.guideTable}>
                <thead>
                  <tr>
                    <th style={{ width: '8%' }}>Phase</th>
                    <th style={{ width: '28%' }}>Theme</th>
                    <th>Key Contribution</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P0</span></td>
                    <td><strong>Integration Test Baseline</strong></td>
                    <td>Established a 12-step centrifuge E2E baseline. Every PR must keep this baseline green — no regressions allowed into main.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P1</span></td>
                    <td><strong>IntentHint Schema Contract</strong></td>
                    <td>Pydantic <code>extra=&quot;forbid&quot;</code> on the Python side + C# <code>IntentHintRecord.Validate</code> on the backend. Deleted ~20 schema-drift P-Fix patches that were patching symptoms, not the contract.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P2</span></td>
                    <td><strong>post-step Task.Run async</strong></td>
                    <td>Moved 11 user-invisible DB writes (audit, capability strengthen, telemetry) to fire-and-forget <code>Task.Run</code>. Saves 3-6s per step — user only waits for the actual MCP execution.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P3</span></td>
                    <td><strong>Verify path via schema</strong></td>
                    <td>Verify steps now skip LLM routing entirely and route through the schema-driven VerifyEngine. Verify latency: 19-26s &rarr; &le;3s.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P4</span></td>
                    <td><strong>Remove Task.Delay(2000)</strong></td>
                    <td>Removed a hard-coded 2s sleep before every verify retry. The wait was a workaround for a race that no longer exists after P3.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P5</span></td>
                    <td><strong>TemplateHash column</strong></td>
                    <td>Added <code>TemplateHash</code> to <code>CapabilityLearned</code>. When <code>page_template.py.tpl</code> changes, stale cache entries are detected automatically — no more FastPath serving outdated scripts.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P6</span></td>
                    <td><strong>Template cleanup</strong></td>
                    <td>Deleted 39 <code>print()</code> statements + 30 duplicate helper functions across templates. Fixed <code>_modal_is_open</code> being defined twice in the same file (shadowing bug).</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P7</span></td>
                    <td><strong>Auto-generated helper_manifest.json</strong></td>
                    <td>Script now scans all templates and produces <code>helper_manifest.json</code>: 223 helpers total, 62 duplicates flagged, 4 dead-code helpers identified.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P8</span></td>
                    <td><strong>Test impact map</strong></td>
                    <td><code>test_impact_map.json</code> maps 21 templates &times; 53 four-tuples. Changing a shared helper now shows exactly which tests need to be re-run.</td>
                  </tr>
                  <tr>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>P9</span></td>
                    <td><strong>HelperManifest visualization page</strong></td>
                    <td>New <code>/helper-manifest</code> route renders the P7 manifest as a searchable, filterable UI — closes the loop from data to developer-facing visibility.</td>
                  </tr>
                </tbody>
              </table>

              <div className={`${styles.insightBox} ${styles.insightBoxSuccess}`} style={{ marginTop: 16 }}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why &quot;surgical cuts&quot;?</div>
                  Each P-phase is one focused change with a clear before/after metric. No mega-PRs, no
                  simultaneous refactors. If P3 regresses, only P3 is reverted — P0/P1/P2 stay in.
                </div>
              </div>
            </div>

            {/* ─── Section 2: V7 — Cross-Project Reuse Outlook ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-layer-group" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V7 — Cross-Project Reuse Outlook (NOT yet started)</div>
                  <div className={styles.sectionSubtitle}>Introduces a new shared library tier — 80% shared + 20% project-specific</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-sitemap" style={{ color: '#6b21b0' }} />
                  Three-Tier Architecture (Proposed)
                </div>
                <div className={styles.cardBody}>
                  <pre className={styles.codeBlock}>{`┌─────────────────────────────────────────────────────────────────────┐
│  Tier 1: Shared Library  (NEW in V7)                                │
│  ─────────────────────────────────────────────────────────────────  │
│   shared_actions/         # cross-project actions (click, fill,     │
│                           #   verify, navigate, scroll, keyboard)   │
│   shared_packs/                                               │
│     ├─ ant_design_pack/    # Ant Design locators + helpers         │
│     ├─ element_plus_pack/  # Element Plus locators + helpers       │
│     ├─ shadcn_pack/        # shadcn/ui (radix-ui) locators         │
│     └─ native_pack/        # raw HTML elements                     │
│   shared_ui_helpers.py.tpl # dismiss_popups, wait_for_stable, ...  │
│   shared_constants.yaml    # selectors, timeouts, force-dismiss    │
└─────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼  (project picks the pack it needs)
┌─────────────────────────────────────────────────────────────────────┐
│  Tier 2: Project Layer  (preserved from V6)                         │
│  ─────────────────────────────────────────────────────────────────  │
│   probe.yaml              # project-specific probe definitions      │
│   recording.gen.yaml      # recording-time NL conversion rules      │
│   page_template.py.tpl    # project page template (uses Tier 1)     │
│   CapabilityLearned (DB)  # project-scoped learned cache            │
└─────────────────────────────────────────────────────────────────────┘
                                  │
                                  ▼
┌─────────────────────────────────────────────────────────────────────┐
│  Tier 3: Runtime Layer  (preserved from V6)                         │
│  ─────────────────────────────────────────────────────────────────  │
│   L0  -> L8  fallback chain (probe -> audit_dom -> LLM -> locked)   │
└─────────────────────────────────────────────────────────────────────┘`}</pre>
                </div>
              </div>

              <div className={styles.comparison}>
                <div className={styles.comparisonBad}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelBad}`}>
                    <i className="fas fa-times-circle" /> Before V7 (current)
                  </div>
                  <div className={styles.cardBody}>
                    Each project (oneforma, flow, ups, centrifuge_pricing) maintains its own
                    <code> page_template.py.tpl</code> with duplicated helpers for
                    <code> dismiss_popups</code>, <code> wait_for_stable</code>, modal detection, etc.
                    A bug in oneforma&apos;s modal detection is fixed 4 times across 4 projects —
                    or worse, fixed in 3 and forgotten in the 4th.
                  </div>
                </div>
                <div className={styles.comparisonGood}>
                  <div className={`${styles.comparisonLabel} ${styles.comparisonLabelGood}`}>
                    <i className="fas fa-check-circle" /> After V7 (target)
                  </div>
                  <div className={styles.cardBody}>
                    <code>dismiss_popups</code> lives once in <code>shared_ui_helpers.py.tpl</code>.
                    Project selects a UI pack (e.g., <code>ant_design_pack</code>) via
                    <code> shared_constants.yaml</code>. Bug fixed once, all 4 projects benefit.
                    Target: 80% shared code + 20% project-specific.
                  </div>
                </div>
              </div>

              <div className={`${styles.insightBox} ${styles.insightBoxInfo}`}>
                <i className={`fas fa-link ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>V7 depends on V6</div>
                  V7 cannot start without:
                  <ul style={{ margin: '6px 0 0 18px' }}>
                    <li><strong>P1</strong> (schema contract) — shared actions need a strict schema or V7 will re-create the schema-drift mess V6 cleaned up.</li>
                    <li><strong>P6</strong> (template cleanup) — duplicates must be removed before promoting them to the shared layer.</li>
                    <li><strong>P7 + P8</strong> (helper_manifest + test_impact_map) — without these, refactoring to shared has no safety net.</li>
                    <li><strong>P5</strong> (TemplateHash) — FastPath must be safe before sharing templates across projects.</li>
                  </ul>
                </div>
              </div>

              <div className={`${styles.insightBox} ${styles.insightBoxWarn}`}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why V7 is a separate phase</div>
                  V6 is <strong>stability</strong> (surgical cuts to existing code). V7 is
                  <strong> architecture</strong> (a new layer). Mixing them would create huge PRs
                  that are impossible to review or revert. V6 first, verify, then V7.
                </div>
              </div>
            </div>

            {/* ─── Section 3: Real-World Breakpoints B1-B9 ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-bug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Real-World Breakpoints (B1-B9)</div>
                  <div className={styles.sectionSubtitle}>Each breakpoint produced a lesson that became a permanent rule or code pattern</div>
                </div>
              </div>

              <table className={styles.guideTable}>
                <thead>
                  <tr>
                    <th style={{ width: '5%' }}>#</th>
                    <th style={{ width: '28%' }}>Breakpoint</th>
                    <th style={{ width: '12%' }}>Status</th>
                    <th>Key Lesson</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>B1</strong></td>
                    <td>CapabilityGap project field inconsistency (pid_xxx vs oneforma)</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>Log value &ne; stored value. BLL layer <code>NormalizeProjectKey</code> is the single source of truth — DB always stores <code>oneforma</code>.</td>
                  </tr>
                  <tr>
                    <td><strong>B2</strong></td>
                    <td>strict mode retry bypassed HealRouter</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>All retry paths (including strict-mode retries) must go through <code>HealRouter.Classify</code> with the case context — no exceptions.</td>
                  </tr>
                  <tr>
                    <td><strong>B3</strong></td>
                    <td>cascaded_failure did not trigger early-fail</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>Added <code>FailFast</code> strategy to HealRouter. When <code>IsCascadedFailure=true</code>, skip retry entirely — failing fast is kinder than 6 retries that all fail.</td>
                  </tr>
                  <tr>
                    <td><strong>B4</strong></td>
                    <td>AutoLockHealedStepsAsync was dead code</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>ClosedLoopService got a static <code>RecordHealedStep</code> cache + <code>FinalizeAsync</code> hook. Retry-success path now records healed steps so they can be auto-locked.</td>
                  </tr>
                  <tr>
                    <td><strong>B5</strong></td>
                    <td>ClosedLoopService doesn&apos;t handle Recording status</td>
                    <td><span className={`${styles.tag} ${styles.tagOrange}`}>PENDING</span></td>
                    <td>Must explicitly skip <code>Recording</code> state (= 5) in the closed-loop check. Currently only checks <code>Finished</code> — a Dify callback during Recording could wrongly mark the case as Finished.</td>
                  </tr>
                  <tr>
                    <td><strong>B6</strong></td>
                    <td>L1VerdictEngine misclassified Create button as MODAL_TRIGGER</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>Added <code>has_modal_open</code> parameter. A button is only MODAL_TRIGGER if a modal is actually open after the click — not just because the button label says &quot;Create&quot;.</td>
                  </tr>
                  <tr>
                    <td><strong>B7</strong></td>
                    <td>radix-ui / shadcn-dialog modal detection failure</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>radix-ui <code>Dialog</code> lacks <code>aria-modal=&quot;true&quot;</code> (only sets <code>data-state=&quot;open&quot;</code>). Added 4 new selectors — see B7 case study below.</td>
                  </tr>
                  <tr>
                    <td><strong>B8</strong></td>
                    <td>CapabilityLearnedEntity missing TemplateHash column</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED (V6 P5)</span></td>
                    <td>EF migration + backfill. Without TemplateHash, FastPath served stale cached scripts after template edits.</td>
                  </tr>
                  <tr>
                    <td><strong>B9</strong></td>
                    <td>AutoJob slow SQL — SELECT * loading 1MB+ Base64</td>
                    <td><span className={`${styles.tag} ${styles.tagGreen}`}>FIXED</span></td>
                    <td>New <code>GetRunningLightListByProjectAsync</code> with <code>.Select()</code> projection excluding big Base64 fields. 18s &rarr; &lt;500ms.</td>
                  </tr>
                </tbody>
              </table>
            </div>

            {/* ─── Section 4: B7 Case Study ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-magnifying-glass" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>B7 Case Study — radix-ui Modal Detection</div>
                  <div className={styles.sectionSubtitle}>When L1 verify says modal_appeared=False but the user can see the modal, check the UI library</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-exclamation-circle" style={{ color: '#f5222d' }} /> Symptom
                </div>
                <div className={styles.cardBody}>
                  <code>centrifuge_pricing</code> Step 7 <em>&quot;Click the &apos;Create&apos; button&quot;</em>
                  failed with <code>MODAL_NOT_OPENED</code>. Every <code>HealSignal</code> log line
                  showed <code>HasModal=False(btns=0)</code> even though the modal was visibly open on
                  screen. All retries failed the same way.
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-search" style={{ color: '#0066ff' }} /> Root Cause
                </div>
                <div className={styles.cardBody}>
                  <code>centrifuge_pricing</code> uses <strong>radix-ui Dialog</strong> (shadcn-dialog),
                  not Ant Design. The original 3 modal selectors all assumed Ant Design&apos;s
                  <code> aria-modal=&quot;true&quot;</code> attribute. radix-ui <code>Dialog</code>
                  <strong>does not set <code>aria-modal=&quot;true&quot;</code></strong> — it only sets
                  <code> data-state=&quot;open&quot;</code>. So the count came back 0 and the modal was
                  treated as &quot;not open&quot;.
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code" style={{ color: '#00a63e' }} /> Fix (added to countVisible chain)
                </div>
                <pre className={styles.codeBlock}>{`// radix-ui / shadcn-dialog (centrifuge_pricing uses this)
try { modal_count += countVisible('[data-radix-dialog-content]'); } catch(e) {}
try { modal_count += countVisible('[role="dialog"][data-state="open"]'); } catch(e) {}
try { modal_count += countVisible('.shadcn-dialog:not([hidden]):not([style*="display: none"])'); } catch(e) {}
// vaul-drawer (mobile drawer, part of the radix-ui ecosystem)
try { modal_count += countVisible('[vaul-drawer]'); } catch(e) {}`}</pre>
              </div>

              <div className={`${styles.insightBox} ${styles.insightBoxDanger}`}>
                <i className={`fas fa-bookmark ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Lesson (added to diagnostic SOP)</div>
                  When L1 verify reports <code>modal_appeared=False</code> but the user confirms the
                  modal is visible, <strong>ALWAYS check the project&apos;s UI library first</strong>.
                  Ant Design &ne; Element Plus &ne; shadcn/ui &ne; native HTML. Each has different
                  modal markers. This is also a primary motivation for V7&apos;s
                  <code> shared_packs/</code> tier.
                </div>
              </div>
            </div>

            {/* ─── Section 5: B9 Case Study ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-tachometer-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>B9 Case Study — AutoJob Slow SQL</div>
                  <div className={styles.sectionSubtitle}>18s query exhausting ADO.NET pool &rarr; 500ms with a .Select() projection</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-exclamation-circle" style={{ color: '#f5222d' }} /> Symptom
                </div>
                <div className={styles.cardBody}>
                  <code>PostTestCaseToAIAgentJob.cs</code> AutoJob queries took <strong>18+ seconds</strong>
                  on Azure SQL. The ADO.NET connection pool was exhausted, cascading timeouts into the
                  Web API and even unrelated endpoints.
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-search" style={{ color: '#0066ff' }} /> Root Cause
                </div>
                <div className={styles.cardBody}>
                  The job called <code>GetList(param)</code> — a generic repository method that does
                  <code> SELECT *</code>. For <code>TestCaseRunResultEntity</code> that means loading:
                  <ul style={{ margin: '8px 0 0 18px' }}>
                    <li><code>ActualResult</code> — Base64-encoded, frequently 1MB+</li>
                    <li><code>TestStepComplete</code> — Base64-encoded, frequently 500KB+</li>
                    <li><code>IssueSummary</code> — long text</li>
                  </ul>
                  The job only needed <code>Id</code>, <code>RunGuid</code>, <code>RunStatus</code>,
                  and <code>TestCaseId</code> — but every row came back fully loaded.
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-code" style={{ color: '#00a63e' }} /> Fix
                </div>
                <div className={styles.cardBody}>
                  New <code>GetRunningLightListByProjectAsync</code> method with a
                  <code> .Select()</code> projection that returns only the lightweight columns.
                  Three call sites in AutoJob were updated to use the new method. Existing
                  <code> GetList</code> was left untouched (other callers need the full row).
                </div>
                <pre className={styles.codeBlock}>{`// Before (B9): SELECT * — loads ActualResult, TestStepComplete, IssueSummary
var list = await _repo.GetList(param);

// After (B9): project only the columns AutoJob needs
var list = await _repo.Entities
    .Where(x => x.ProjectId == projectId && runningStatuses.Contains(x.RunStatus))
    .Select(x => new TestCaseRunResultLightResult {
        Id = x.Id,
        RunGuid = x.RunGuid,
        RunStatus = x.RunStatus,
        TestCaseId = x.TestCaseId
    })
    .ToListAsync();

// Result: 18s+ -> <500ms (36x speedup), connection pool pressure gone`}</pre>
              </div>

              <div className={`${styles.insightBox} ${styles.insightBoxWarn}`}>
                <i className={`fas fa-bookmark ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Lesson</div>
                  Generic <code>GetList</code> is fine for admin UIs (need full row to render). For
                  background jobs, <strong>always project to a lightweight DTO</strong>. This is
                  especially true for any entity with Base64-encoded columns — those grow without
                  bound.
                </div>
              </div>
            </div>

            {/* ─── Section 6: antd v5 API Cleanup ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-paint-roller" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>antd v5 API Cleanup</div>
                  <div className={styles.sectionSubtitle}>Native components migrated to v5 names; wrapper components keep their existing interface</div>
                </div>
              </div>

              <table className={styles.guideTable}>
                <thead>
                  <tr>
                    <th style={{ width: '30%' }}>antd v4 (deprecated)</th>
                    <th style={{ width: '30%' }}>antd v5 (current)</th>
                    <th>Scope</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><code>visible=&#123;...&#125;</code></td>
                    <td><code>open=&#123;...&#125;</code></td>
                    <td>Modal / Drawer native components</td>
                  </tr>
                  <tr>
                    <td><code>destroyOnClose</code></td>
                    <td><code>destroyOnHidden</code></td>
                    <td>Modal / Drawer native components</td>
                  </tr>
                  <tr>
                    <td><code>bodyStyle=&#123;...&#125;</code></td>
                    <td><code>styles=&#123;&#123; body: ... &#125;&#125;</code></td>
                    <td>Modal / Drawer native components</td>
                  </tr>
                </tbody>
              </table>

              <div className={`${styles.insightBox} ${styles.insightBoxInfo}`} style={{ marginTop: 16 }}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Wrapper components keep their interface</div>
                  Custom wrappers (<code>BatchActionModal</code>, <code>StatusModal</code>,
                  <code> ActionModal</code>, <code>CustomModalBlue</code>, <code>CustomModalProcess</code>,
                  <code> CustomModal</code>, <code>DeleteConfirmModal</code>) still expose a
                  <code> visible</code> prop in their interface. The migration is internal: the
                  underlying <code>&lt;Modal&gt;</code> now receives <code>open=&#123;visible&#125;</code>.
                  This avoids touching hundreds of call sites while satisfying antd v5.
                </div>
              </div>
            </div>

            {/* ─── Section 7: HelperManifest UI Entry ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-table" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>HelperManifest Visualization (V6 P9)</div>
                  <div className={styles.sectionSubtitle}>The /helper-manifest route closes the loop from P7 data to developer-facing visibility</div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-door-open" style={{ color: '#0066ff' }} /> Entry Point
                </div>
                <div className={styles.cardBody}>
                  Top navigation &rarr; <strong>Docs</strong> dropdown &rarr; <strong>Helper Manifest</strong>.
                  Direct URL: <code>/helper-manifest</code>.
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-list" style={{ color: '#6b21b0' }} /> Features
                </div>
                <div className={styles.cardBody}>
                  <ul style={{ margin: '0 0 0 18px' }}>
                    <li><strong>Search</strong> — full-text search across helper names and bodies.</li>
                    <li><strong>Filter</strong> — All / Shared / Overridden / Orphan (defined but never referenced).</li>
                    <li><strong>Project dropdown</strong> — switch between <code>oneforma</code>, <code>flow</code>, <code>ups</code>, <code>centrifuge_pricing</code>.</li>
                    <li><strong>Code snippet expand</strong> — click a row to expand and see the full helper body inline.</li>
                  </ul>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-database" style={{ color: '#00a63e' }} /> Data Sources
                </div>
                <div className={styles.cardBody}>
                  The page merges two V6 artifacts:
                  <ul style={{ margin: '8px 0 0 18px' }}>
                    <li><strong>P7 manifest</strong> — <code>helper_manifest.json</code> (223 helpers, 62 duplicates, 4 dead code).</li>
                    <li><strong>P8 test impact map</strong> — <code>test_impact_map.json</code> (<code>impact_map.helpers</code> section: which helpers are touched by which four-tuples).</li>
                  </ul>
                  Together they answer two questions at once: <em>&quot;What helpers exist?&quot;</em>
                  (P7) and <em>&quot;What tests do I need to re-run if I change this helper?&quot;</em> (P8).
                </div>
              </div>

              <div className={`${styles.insightBox} ${styles.insightBoxSuccess}`}>
                <i className={`fas fa-circle-check ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why this matters for V7</div>
                  Before promoting a helper to the V7 shared layer, developers can now check the
                  manifest: is it already shared? Is it overridden in any project? Is it dead code?
                  This turns &quot;should I promote this?&quot; from a guess into a query.
                </div>
              </div>
            </div>

            <div className={styles.guideFooter}>
              V6 Surgical Cuts &amp; V7 Outlook &middot; Stability &amp; Reuse Roadmap &middot; Centific 2026
            </div>
          </div>
        </>
      )}
    </div>
  );

};

export default McpGuide;
