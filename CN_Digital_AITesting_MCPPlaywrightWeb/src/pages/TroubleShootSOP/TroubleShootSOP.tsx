import { useState } from 'react';
import styles from '../McpGuide/index.module.less';

/* ═══════════════════════════════════════════════════════════════════════════
 *  TroubleShootSOP.tsx — Case Failure Diagnostic Standard Operating Procedure
 *
 *  Evidence-driven, not guess-driven. Every case failure MUST follow this flow.
 *  No step may be skipped. No code changes without evidence.
 *
 *  Source: .trae/rules/case-fail-diagnostic-sop.md
 * ═══════════════════════════════════════════════════════════════════════════ */

// ─── Collapsible Component ───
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
  | 'sop-flow'
  | 'known-breakpoints'
  | 'is-visible-pattern'
  | 'find-do-split'
  | 'honest-audit'
  | 'restart-commands';

const TroubleShootSOP = () => {
  const [activeTab, setActiveTab] = useState<TabKey>('overview');

  return (
    <div className={styles.guidePage}>
      {/* ─── Top Navigation ─── */}
      <div className={styles.topNav}>
        <div className={styles.topNavInner}>
          <div className={styles.topNavBrand}>
            <i className="fas fa-stethoscope" />
            Case Failure Diagnostic SOP
          </div>
          <div className={styles.topNavTabs}>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'overview' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('overview')}
            >
              <i className="fas fa-flag" style={{ marginRight: 6 }} />Overview
            </button>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'sop-flow' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('sop-flow')}
            >
              <i className="fas fa-list-ol" style={{ marginRight: 6 }} />
              Mandatory SOP Flow
            </button>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'known-breakpoints' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('known-breakpoints')}
            >
              <i className="fas fa-bug" style={{ marginRight: 6 }} />
              Known Breakpoints
            </button>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'is-visible-pattern' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('is-visible-pattern')}
            >
              <i className="fas fa-eye" style={{ marginRight: 6 }} />
              is_visible Fix Pattern
            </button>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'find-do-split' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('find-do-split')}
            >
              <i className="fas fa-code-branch" style={{ marginRight: 6 }} />
              Find/Do Phase Split
            </button>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'honest-audit' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('honest-audit')}
            >
              <i className="fas fa-search" style={{ marginRight: 6 }} />
              Honest Audit
            </button>
            <button
              className={`${styles.topNavTab} ${
                activeTab === 'restart-commands' ? styles.topNavTabActive : ''
              }`}
              onClick={() => setActiveTab('restart-commands')}
            >
              <i className="fas fa-power-off" style={{ marginRight: 6 }} />
              Restart Commands
            </button>
          </div>
        </div>
      </div>

      {/* ─── Hero ─── */}
      <div className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>
            <i className="fas fa-shield-halved" /> Evidence-Driven Debugging
          </div>
          <h1>Case Failure Diagnostic SOP</h1>
          <p className={styles.heroDesc}>
            A mandatory standard operating procedure for diagnosing test case
            failures. Evidence first, never guess. No step may be skipped, no
            code changes without proof.
          </p>
        </div>
      </div>

      {/* ─── Content ─── */}
      <div className={styles.contentWrap}>
        {activeTab === 'overview' && <OverviewTab />}
        {activeTab === 'sop-flow' && <SopFlowTab />}
        {activeTab === 'known-breakpoints' && <KnownBreakpointsTab />}
        {activeTab === 'is-visible-pattern' && <IsVisiblePatternTab />}
        {activeTab === 'find-do-split' && <FindDoSplitTab />}
        {activeTab === 'honest-audit' && <HonestAuditTab />}
        {activeTab === 'restart-commands' && <RestartCommandsTab />}
      </div>
    </div>
  );
};

export default TroubleShootSOP;

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: Overview
 * ═══════════════════════════════════════════════════════════════════════════ */
const OverviewTab = () => (
  <>
    <div className={styles.section}>
      <div className={styles.sectionHeader}>
        <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
          <i className="fas fa-bullseye" />
        </div>
        <div>
          <div className={styles.sectionTitle}>Core Principle</div>
          <div className={styles.sectionSubtitle}>
            Evidence-driven, not guess-driven
          </div>
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardTitle}>
          <i className="fas fa-quote-left" style={{ color: '#0066ff' }} />
          The Golden Rule
        </div>
        <div className={styles.cardBody}>
          When a case fails, evidence MUST be collected in the order defined
          below. No step may be skipped. No code may be changed when evidence is
          insufficient. Symptom-level patches (adding modal validation,
          <code> scroll_into_view</code>, popup dismissal) are prohibited
          unless the audit data explicitly proves they are the root cause.
        </div>
      </div>
    </div>

    <div className={styles.section}>
      <div className={styles.sectionHeader}>
        <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
          <i className="fas fa-server" />
        </div>
        <div>
          <div className={styles.sectionTitle}>Service Endpoints</div>
          <div className={styles.sectionSubtitle}>
            Three services must stay online during debugging
          </div>
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardTitle}>
          <i className="fas fa-network-wired" style={{ color: '#00a63e' }} />
          Service Matrix
        </div>
        <div className={styles.cardBody}>
          <table
            style={{
              width: '100%',
              borderCollapse: 'collapse',
              marginTop: 12,
              fontSize: 14,
            }}
          >
            <thead>
              <tr
                style={{
                  background: '#f0f5ff',
                  borderBottom: '2px solid #0066ff',
                }}
              >
                <th style={{ padding: '10px', textAlign: 'left' }}>Service</th>
                <th style={{ padding: '10px', textAlign: 'left' }}>URL</th>
                <th style={{ padding: '10px', textAlign: 'left' }}>Log Path</th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                <td style={{ padding: '10px' }}>
                  <strong>Backend API</strong>
                </td>
                <td style={{ padding: '10px' }}>
                  <code>http://localhost:5001</code>
                </td>
                <td style={{ padding: '10px' }}>
                  <code>
                    cn_digital_aitesting_mcpplaywright/YiSha.Web/YiSha.Admin.WebApi/bin/Debug/net8.0/logs/{'{date}'}.log
                  </code>
                </td>
              </tr>
              <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                <td style={{ padding: '10px' }}>
                  <strong>Frontend</strong>
                </td>
                <td style={{ padding: '10px' }}>
                  <code>http://localhost:5173</code>
                </td>
                <td style={{ padding: '10px' }}>
                  <em>Browser console / Network panel</em>
                </td>
              </tr>
              <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                <td style={{ padding: '10px' }}>
                  <strong>MCP Server</strong>
                </td>
                <td style={{ padding: '10px' }}>
                  <code>http://localhost:8002</code>
                </td>
                <td style={{ padding: '10px' }}>
                  <code>CN_Digital_AITesting_MCPPlaywrightCMP/logs/mcp-{'{date}'}.log</code>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div className={styles.section}>
      <div className={styles.sectionHeader}>
        <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
          <i className="fas fa-lightbulb" />
        </div>
        <div>
          <div className={styles.sectionTitle}>Key Rules</div>
          <div className={styles.sectionSubtitle}>
            Four rules that prevent debug loops
          </div>
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardTitle}>
          <i className="fas fa-user-shield" style={{ color: '#f5222d' }} />
          Rule 1: User Feedback Has Priority
        </div>
        <div className={styles.cardBody}>
          When user feedback conflicts with the assistant's judgment,{' '}
          <strong>believe the user immediately</strong>:
          <ul style={{ marginTop: 8, paddingLeft: 20 }}>
            <li>
              User says <em>&quot;I can see the button&quot;</em> →
              <code> is_visible</code> must be returning a false negative.
            </li>
            <li>
              User says <em>&quot;The code was overwritten&quot;</em> → run{' '}
              <code>git reflog</code> immediately.
            </li>
            <li>
              User says <em>&quot;This popup is not noise&quot;</em> → revert
              the popup dismissal logic.
            </li>
          </ul>
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardTitle}>
          <i className="fas fa-ban" style={{ color: '#d48806' }} />
          Rule 2: Do Not Spin on Symptoms
        </div>
        <div className={styles.cardBody}>
          <table
            style={{
              width: '100%',
              borderCollapse: 'collapse',
              marginTop: 12,
              fontSize: 14,
            }}
          >
            <thead>
              <tr style={{ background: '#fff7e6' }}>
                <th style={{ padding: '8px', textAlign: 'left' }}>Symptom</th>
                <th style={{ padding: '8px', textAlign: 'left' }}>
                  Wrong Direction
                </th>
                <th style={{ padding: '8px', textAlign: 'left' }}>
                  Correct Direction
                </th>
              </tr>
            </thead>
            <tbody>
              <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                <td style={{ padding: '8px' }}>Button not clicked</td>
                <td style={{ padding: '8px', color: '#f5222d' }}>
                  Add modal verification
                </td>
                <td style={{ padding: '8px', color: '#00a63e' }}>
                  Check <code>is_visible</code> false negative → add{' '}
                  <code>count()&gt;0</code> fallback
                </td>
              </tr>
              <tr>
                <td style={{ padding: '8px' }}>Page navigation failed</td>
                <td style={{ padding: '8px', color: '#f5222d' }}>
                  Increase timeout blindly
                </td>
                <td style={{ padding: '8px', color: '#00a63e' }}>
                  Inspect audit_dom to verify element state
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardTitle}>
          <i className="fas fa-minimize" style={{ color: '#6b21b0' }} />
          Rule 3: Do Not Over-Modify
        </div>
        <div className={styles.cardBody}>
          Only modify code that genuinely needs fixing. Do not add defensive
          modal validation, <code>scroll_into_view</code>, or unrelated popup
          logic. Before fixing, inspect the audit data to confirm element state
          — never add logic based on intuition.
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardTitle}>
          <i className="fas fa-layer-group" style={{ color: '#13c2c2' }} />
          Rule 4: Fix All Similar Issues At Once
        </div>
        <div className={styles.cardBody}>
          <ul style={{ marginTop: 8, paddingLeft: 20 }}>
            <li>
              Found <code>is_visible</code> hazard in{' '}
              <code>_locate_page_button</code> → also fix{' '}
              <code>_locate_page_link</code>.
            </li>
            <li>
              Found issue in oneforma project → check flow / ups projects for
              the same pattern.
            </li>
          </ul>
        </div>
      </div>
    </div>

    <div className={styles.section}>
      <div className={styles.sectionHeader}>
        <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
          <i className="fas fa-stream" />
        </div>
        <div>
          <div className={styles.sectionTitle}>Serial Execution Strategy</div>
          <div className={styles.sectionSubtitle}>
            One case at a time, full log analysis before retry
          </div>
        </div>
      </div>
      <div className={styles.card}>
        <div className={styles.cardBody}>
          <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
            <li>
              Launch only ONE case via <em>Run from start</em> at a time.
            </li>
            <li>When a case passes, move on to the next one.</li>
            <li>
              When a case fails, perform full log analysis to locate the root
              cause, fix, then re-run the same case.
            </li>
            <li>
              Do NOT batch-launch multiple cases — interleaved logs make root
              cause analysis impossible.
            </li>
          </ul>
        </div>
      </div>
    </div>
  </>
);

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: SOP Flow (6 mandatory steps)
 * ═══════════════════════════════════════════════════════════════════════════ */
const SopFlowTab = () => (
  <div className={styles.section}>
    <div className={styles.sectionHeader}>
      <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
        <i className="fas fa-list-check" />
      </div>
      <div>
        <div className={styles.sectionTitle}>
          Mandatory Diagnostic Flow — 6 Steps
        </div>
        <div className={styles.sectionSubtitle}>
          No step may be skipped. Evidence first.
        </div>
      </div>
    </div>

    {/* Step 1 */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <span
          style={{
            background: '#0066ff',
            color: 'white',
            borderRadius: '50%',
            width: 28,
            height: 28,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          1
        </span>
        Query Backend Log (filter by runGuid)
      </div>
      <div className={styles.cardBody}>
        <p>
          <strong>Grep pattern:</strong>{' '}
          <code>runGuid={'{runGuid}'}.*Step[0-9]</code>
        </p>
        <p>
          <strong>File:</strong> backend log of the current day.
        </p>
        <p style={{ marginTop: 12 }}>
          <strong>You MUST confirm:</strong>
        </p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>Which step failed? What is the StepNo?</li>
          <li>
            What is the failing <code>resultStatus</code>? (
            <code>failed</code> / <code>error</code> / <code>warning</code>)
          </li>
          <li>What is the error message?</li>
          <li>
            Did strict mode retry trigger? Did the retry succeed?
          </li>
          <li>
            Is there a <code>[HealRouter] strategy=xxx</code> log line?
          </li>
          <li>
            Is there a <code>[CapabilityGap]</code> report log line? What is
            the <code>project</code> field value?
          </li>
        </ul>
      </div>
    </div>

    {/* Step 2 */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <span
          style={{
            background: '#0066ff',
            color: 'white',
            borderRadius: '50%',
            width: 28,
            height: 28,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          2
        </span>
        Query MCP Log (filter by runGuid)
      </div>
      <div className={styles.cardBody}>
        <p>
          <strong>Grep pattern:</strong>{' '}
          <code>runGuid|Step.*passed|Step.*failed|error|Traceback</code>
        </p>
        <p>
          <strong>File:</strong> MCP log of the current day.
        </p>
        <p style={{ marginTop: 12 }}>
          <strong>You MUST confirm:</strong>
        </p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            What script did the LLM generate? (Decode the{' '}
            <code>sample_code</code> base64 string.)
          </li>
          <li>
            What is the script execution error? (Python Traceback.)
          </li>
          <li>
            Was <code>audit_dom</code> captured? Element count and visible
            state?
          </li>
        </ul>
      </div>
    </div>

    {/* Step 3 */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <span
          style={{
            background: '#0066ff',
            color: 'white',
            borderRadius: '50%',
            width: 28,
            height: 28,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          3
        </span>
        Inspect audit-dom JSON (if Step 2 shows audit was captured)
      </div>
      <div className={styles.cardBody}>
        <p>
          <strong>Glob:</strong>{' '}
          <code>**/audit-dom-{'{date}'}-*.json</code>
        </p>
        <p>
          <strong>Read:</strong> the audit file corresponding to the failing
          step.
        </p>
        <p style={{ marginTop: 12 }}>
          <strong>You MUST confirm:</strong>
        </p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            Is the target element <code>count &gt; 0</code>? (Does it exist in
            the DOM?)
          </li>
          <li>
            Is the target element <code>visible = true</code> or{' '}
            <code>false</code>?
          </li>
          <li>
            If <code>count &gt; 0</code> but <code>visible = false</code> →{' '}
            <code>is_visible</code> false negative (caused by{' '}
            <code>position:fixed</code> / <code>transform</code> container).
          </li>
        </ul>
      </div>
    </div>

    {/* Step 4 */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <span
          style={{
            background: '#0066ff',
            color: 'white',
            borderRadius: '50%',
            width: 28,
            height: 28,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          4
        </span>
        Query CapabilityGap Table (via API)
      </div>
      <div className={styles.cardBody}>
        <p>
          <strong>Request:</strong>{' '}
          <code>
            GET http://localhost:5001/api/capabilitygap/list?project=
            {'{oneforma|flow}'}
          </code>
        </p>
        <p style={{ marginTop: 12 }}>
          <strong>You MUST confirm:</strong>
        </p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>Was the failure reported to the Gap table?</li>
          <li>
            Is the <code>project</code> field <code>oneforma</code> /{' '}
            <code>flow</code> or <code>pid_xxx</code>? (If it is{' '}
            <code>pid_xxx</code> → breakpoint B1.)
          </li>
          <li>
            What is the <code>ErrorPattern</code>? What is the{' '}
            <code>RootCauseCode</code>?
          </li>
          <li>
            Is <code>IsCascadedFailure</code> set to <code>true</code> or{' '}
            <code>false</code>?
          </li>
        </ul>
      </div>
    </div>

    {/* Step 5 */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <span
          style={{
            background: '#f5222d',
            color: 'white',
            borderRadius: '50%',
            width: 28,
            height: 28,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          5
        </span>
        Locate Root Cause (based on Step 1–4 evidence)
      </div>
      <div className={styles.cardBody}>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            <strong>Do NOT spin at the symptom level</strong> (e.g., adding
            modal validation, <code>scroll_into_view</code>, popup dismissal).
          </li>
          <li>
            <strong>Pinpoint the exact function and code line</strong> (e.g.,{' '}
            <code>_locate_page_button</code> Priority 3 —{' '}
            <code>is_visible</code> false negative).
          </li>
          <li>
            <strong>Fix all similar issues at once</strong> (e.g., add{' '}
            <code>count()&gt;0</code> fallback to ALL priorities, not just one).
          </li>
        </ul>
      </div>
    </div>

    {/* Step 6 */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <span
          style={{
            background: '#00a63e',
            color: 'white',
            borderRadius: '50%',
            width: 28,
            height: 28,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          6
        </span>
        Fix &amp; Verify
      </div>
      <div className={styles.cardBody}>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            After the fix, validate syntax with{' '}
            <code>
              python -c &quot;import ast; ast.parse(open(...).read())&quot;
            </code>
            .
          </li>
          <li>Restart only the affected service (MCP Server / Backend).</li>
          <li>
            <strong>Do NOT restart services while a case is executing.</strong>
          </li>
          <li>
            Re-run the case and check the backend log to confirm all 9 steps
            passed.
          </li>
        </ul>
      </div>
    </div>
  </div>
);

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: Known Breakpoints
 * ═══════════════════════════════════════════════════════════════════════════ */
const KnownBreakpointsTab = () => {
  const breakpoints = [
    {
      id: 'B1',
      title: 'CapabilityGap project field inconsistency (pid_xxx vs oneforma)',
      status: 'fixed',
      severity: 'critical',
      fix: 'Already normalized in CapabilityGapBLL.NormalizeProjectKey. DB stores oneforma, log shows pid_xxx as input only.',
    },
    {
      id: 'B2',
      title: 'strict mode retry bypasses HealRouter',
      status: 'fixed',
      severity: 'high',
      fix: 'P2: OrchestratorStepExecutor L1574 retry block entry calls HealRouter.Classify (with caseContext), branches by strategy.',
    },
    {
      id: 'B3',
      title: 'cascaded_failure does not trigger early-fail',
      status: 'fixed',
      severity: 'high',
      fix: 'P3: HealRouter adds FailFast enum + IsCascadedFailure check; when Classify returns FailFast, goto skipRetry to skip retry.',
    },
    {
      id: 'B4',
      title: 'AutoLockHealedStepsAsync is dead code (never called)',
      status: 'fixed',
      severity: 'medium',
      fix: 'P1: ClosedLoopService adds static RecordHealedStep cache + FinalizeAsync calls AutoLockHealedStepsAsync; OrchestratorStepExecutor retry-success branch calls RecordHealedStep.',
    },
    {
      id: 'B5',
      title: 'ClosedLoopService does not handle Recording status',
      status: 'fixed',
      severity: 'medium',
      fix: 'ClosedLoopService.cs L131-138 FinalizeAsync explicitly checks RunStatus == TestCaseRunStatus.Recording and returns (skip closed-loop). Comment marks "B5 fix: skip Finished + Recording states".',
    },
    {
      id: 'B6',
      title: 'MODAL_NOT_OPENED_BUT_CLICKED silent false-pass (dom_delta=0 scenario)',
      status: 'fixed',
      severity: 'high',
      fix: 'l1_verdict_engine.py _judge_modal_trigger adds MODAL_NOT_OPENED_ZERO_EFFECT failed branch: when script_action_ok=True + no_effect=True + dom_delta=0, directly judge failed (no longer warning). Backend OrchestratorStepExecutor L4811 l1IsRealFailure adds ModalNotOpenedZeroEffect. Evidence: runGuid=597af1e2 Step25.',
    },
    {
      id: 'B7',
      title: 'L1Verify whitelist downgrade caused Python failed to be misjudged as warning by C#',
      status: 'fixed',
      severity: 'high',
      fix: 'OrchestratorStepExecutor.cs L4833 l1IsRealFailure = true (delete whitelist). Python playwright_manager.py L723-724 only sets _l1_root_cause when status=="failed", so C# L1 failure branch is always Python-failed. Unit test: test_b7_l1_is_real_failure.py (16 tests). Evidence: runGuid=5f46bce1 Step6 INPUT_REJECTED.',
    },
    {
      id: 'B8',
      title: 'Recording panel auto-disappears after Complete',
      status: 'fixed',
      severity: 'medium',
      fix: 'useRecordingPoller.ts L264-292: when RecordingCompleted detected, no longer auto-call setShowModal(false). Instead shows success message "${steps.length} recorded step(s) inserted. Close the panel when ready.", user manually closes. Unit test: useRecordingPoller.complete.test.ts (18 tests).',
    },
    {
      id: 'B9',
      title: 'Recorder drops framework-controlled <select> change events',
      status: 'fixed',
      severity: 'high',
      fix: 'recording_manager.py L1073: `if (!event.isTrusted) return;` adds exception: <select> + change event allows isTrusted=false to pass. Root cause: centrifuge_pricing "Adjustor Type" is framework-controlled <select> (React/Vue controlled component), framework dispatchEvent(new Event(change)) has isTrusted=false → was dropped. Unit test: test_p_fix_controlled_select.py (13 tests).',
    },
    {
      id: 'B10',
      title: 'CrossStepAutoLink collects search input value + Python DOM fallback unconditionally reads search input causing filter mismatch',
      status: 'fixed',
      severity: 'high',
      fix: 'Two-layer fix. C# layer: VerifyIntentBuilder.cs InjectCrossStepValues adds stepVariableLabels parameter, excludes fill steps with label containing "search"/"filter"/"find"/"query". Python layer (root cause): verify_runtime.py.tpl L2636-2682 DOM fallback unconditionally reads search input value and adds to filter_tokens, overriding C# exclusion. Fix chain: OrchestratorModels.cs adds StepVariableLabels; OrchestratorStepExecutor.cs L1468-1473 captures label; VerifyIntentBuilder.cs L396-419 excludes search-class labels; verify_runtime.py.tpl L2636-2682 DOM fallback uses `if not _cross_step_values:` gate. Unit tests: test_p_fix_search_noise_filter.py (16 tests) + test_p_fix_dom_fallback_gating.py (11 tests).',
    },
    {
      id: 'B11',
      title: 'audit_dom hardcodes .ant-*/.el-* selectors, does not consume project css_prefix semantic layer',
      status: 'fixed',
      severity: 'high',
      fix: 'playwright_tools.py _build_inline_audit_js adds css_prefix parameter. When project has semantic_snapshot.css_prefix (e.g. "ai-testing"), calls _build_prefix_aware_audit_js to generate .{prefix}-select/.{prefix}-table selectors, no longer hardcodes .ant-select/.el-select. audit_dom function loads css_prefix from config_loader.get_semantic_snapshot(project). Root cause: testing_coworker uses prefixCls=ai-testing, all .ant-* classes rewritten to .ai-testing-*, but audit_dom still queries .ant-select → count=0 → diagnostic data all empty. Unit test: test_p_fix_audit_prefix.py (38 tests).',
    },
    {
      id: 'B12',
      title: 'CSS prefix injection failure (__SEMANTIC_SNAPSHOT_JSON__ injected as {})',
      status: 'fixed',
      severity: 'critical',
      fix: 'template_base.py ExecutorBase.build() when intent_json missing project field silently falls back to empty snapshot {}, causing _css_prefix_from_snapshot({}) to return .ant-. Fix: when _project is empty, call action_codegen._detect_project(cls.CONTEXT) to derive project from context name (e.g. "testing_coworker_table" → "testing_coworker"). Also adds [InjectTrace] diagnostic logs to 4 files in injection chain. Unit tests: test_p0_semantic_snapshot_injection.py (26 tests) + test_p0_snapshot_diagnostics.py (3 tests) + test_p0_startup_validation.py (11 tests).',
    },
    {
      id: 'B13',
      title: 'antd Table scroll.y splits header/body into separate <table> causing verify_runtime to find 0-row table',
      status: 'fixed',
      severity: 'high',
      fix: 'Two-layer fix (verify_runtime.py.tpl + shared_ui_helpers.py.tpl). Root cause: antd Table with scroll.y splits into two <table> — header table (with <th>, 0 rows <tbody>) and body table (with <tbody> rows, 0 <th>). Two tables in DIFFERENT parent containers. Old _locate_table selector loop matches first table (header), checks tbody tr count=0, finds sibling table in same parent → fails (body is in different container), returns empty header table → verify reports "No data rows found". Fix: (1) shared_ui_helpers.py.tpl _locate_table_with_anchor walks ancestors depth 2-6 to find body table in shared container after same-parent sibling lookup fails. (2) verify_runtime.py.tpl _locate_table() selector loop: when _body_rows == 0 and same-parent + ancestor walk both fail, `continue` to next selector instead of returning empty header table — lets last-resort "most rows" fallback select the table with most data rows. Evidence: runGuid=4736082d Step4.',
    },
    {
      id: 'B14',
      title: 'B10 Python DOM fallback gating defect: after C# excludes search label, Python re-reads search value from DOM',
      status: 'fixed',
      severity: 'high',
      fix: 'Root cause: B10 fix was two-layer (C# + Python), but Python gate `if not _cross_step_values:` is defective. When C# correctly excludes search label fill value (expected_values=[]), gate condition is true (_cross_step_values is empty), DOM fallback executes, re-reads search value from DOM and adds to filter_tokens — B10 C# fix bypassed. Evidence: runGuid=4736082d Step4 — C# log expected_values=[] (correct exclusion), but Python log filter_tokens=["TestCaseName"] ("TestCaseName" came back from DOM search input). Fix: verify_runtime.py.tpl DOM fallback removes search input reads (6 selectors like .ant-input-search input / input[placeholder*="search"] all deleted), only retains filter dropdown reads (.ant-select-selection-item etc.). When filter_tokens is empty, uses row_count_gte_1 fallback. Evidence: runGuid=f2a5cd47 Step4 — after fix filter_tokens=[], fallback="row_count_gte_1", row_count=21, status="passed". Unit test: test_b10_python_search_input_excluded.py (7 tests).',
    },
    {
      id: 'B15',
      title: 'snapshot yaml table.row is bare .ai-testing-table-tbody tr (no measure-row exclusion), causing _locate_row .first to hit antd Table measure-row (height=0, aria-hidden=true) → click 5s timeout',
      status: 'fixed',
      severity: 'high',
      fix: 'Root cause: testing_coworker.yaml semantic_snapshot.table.row field is .ai-testing-table-tbody tr (bare selector, no :not() filter). antd Table with scroll.y inserts a measure-row (height=0, aria-hidden=true, for column width calculation) at tbody top. _locate_row directly uses snapshot row selector, page.locator(".ai-testing-table-tbody tr").first hits measure-row instead of real data row → click 5s timeout. Note _TBODY_TR_NO_MEASURE_SEL constant already had :not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row) filter, but _locate_row prioritizes snapshot row field, bypassing constant. Two-layer fix: (1) testing_coworker.yaml table.row upgraded to .ai-testing-table-tbody tr:not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row). (2) testing_coworker/table_template.py.tpl _locate_row adds defensive upgrade logic (P-Fix-SnapshotRowUpgrade): when snapshot row is bare ...-table-tbody tr (no :not() filter), auto-replace with _TBODY_TR_NO_MEASURE_SEL. Evidence: runGuid=426c9551 Step3 → 9f365dd0 Step3 L1 PASSED, 4 steps all passed. Unit test: test_p_fix_locate_row_measure_exclusion.py (13 tests).',
    },
  ];

  const statusColors: Record<string, string> = {
    unfixed: '#f5222d',
    fixed: '#00a63e',
    pending: '#d48806',
  };

  const severityColors: Record<string, string> = {
    critical: '#f5222d',
    high: '#d48806',
    medium: '#6b21b0',
    low: '#13c2c2',
  };

  return (
    <div className={styles.section}>
      <div className={styles.sectionHeader}>
        <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
          <i className="fas fa-bug" />
        </div>
        <div>
          <div className={styles.sectionTitle}>Known Breakpoints</div>
          <div className={styles.sectionSubtitle}>
            Active issues to track — update status after each fix
          </div>
        </div>
      </div>

      <div className={styles.card}>
        <div className={styles.cardBody}>
          <table
            style={{
              width: '100%',
              borderCollapse: 'collapse',
              fontSize: 14,
            }}
          >
            <thead>
              <tr
                style={{
                  background: '#f0f5ff',
                  borderBottom: '2px solid #0066ff',
                }}
              >
                <th style={{ padding: '10px', textAlign: 'left' }}>#</th>
                <th style={{ padding: '10px', textAlign: 'left' }}>Breakpoint</th>
                <th style={{ padding: '10px', textAlign: 'left' }}>Status</th>
                <th style={{ padding: '10px', textAlign: 'left' }}>Severity</th>
                <th style={{ padding: '10px', textAlign: 'left' }}>Fix Plan</th>
              </tr>
            </thead>
            <tbody>
              {breakpoints.map((bp) => (
                <tr
                  key={bp.id}
                  style={{ borderBottom: '1px solid #eef2f6' }}
                >
                  <td style={{ padding: '10px' }}>
                    <strong>{bp.id}</strong>
                  </td>
                  <td style={{ padding: '10px' }}>{bp.title}</td>
                  <td style={{ padding: '10px' }}>
                    <span
                      style={{
                        background: statusColors[bp.status] + '20',
                        color: statusColors[bp.status],
                        padding: '2px 10px',
                        borderRadius: 12,
                        fontSize: 12,
                        fontWeight: 600,
                        textTransform: 'uppercase',
                      }}
                    >
                      {bp.status}
                    </span>
                  </td>
                  <td style={{ padding: '10px' }}>
                    <span
                      style={{
                        color: severityColors[bp.severity],
                        fontWeight: 600,
                      }}
                    >
                      {bp.severity}
                    </span>
                  </td>
                  <td style={{ padding: '10px' }}>
                    <code style={{ fontSize: 12 }}>{bp.fix}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <Collapsible
        title="B1 — CapabilityGap project field inconsistency (FIXED)"
        defaultOpen
      >
        <p>
          <strong>Original Symptom:</strong> Log output showed{' '}
          <code>project=pid_852574561168793600</code>, appearing as if Gap
          records used inconsistent project keys.
        </p>
        <p>
          <strong>Investigation:</strong> DB query confirmed all rows have{' '}
          <code>project=oneforma</code>. The log string was the pre-normalize
          input value, not the stored value.
        </p>
        <p>
          <strong>Resolution:</strong>{' '}
          <code>CapabilityGapBLL.NormalizeProjectKey</code> (L41-69) already
          converts <code>pid_xxx</code> → project name via cache + ProjectBLL.
          No code change needed.
        </p>
        <p style={{ marginTop: 12 }}>
          <span
            style={{
              background: '#00a63e20',
              color: '#00a63e',
              padding: '4px 12px',
              borderRadius: 12,
              fontSize: 12,
              fontWeight: 600,
            }}
          >
            ✅ FIXED — already working as designed
          </span>
        </p>
      </Collapsible>

      <Collapsible title="B2 — strict mode retry bypasses HealRouter">
        <p>
          <strong>Symptom:</strong> When strict mode triggers a retry, it goes
          through simple retry at L1574 and never calls{' '}
          <code>HealRouter.Classify</code> at L1736.
        </p>
        <p>
          <strong>Impact:</strong> HealRouter rules (AutoHealScript,
          LmslReRoute, etc.) are not applied to strict mode retries.
        </p>
        <p>
          <strong>Fix:</strong> Before L1574 retry, invoke{' '}
          <code>HealRouter.Classify(_lastStepHealSignal, step.Action, errorMsg,
          hint)</code> and route by the returned strategy.
        </p>
      </Collapsible>

      <Collapsible title="B3 — cascaded_failure does not trigger early-fail">
        <p>
          <strong>Symptom:</strong> When Step N fails, strict mode retries
          Step N even if the root cause is Step N-1 (e.g., home card did not
          pop up, URL did not change).
        </p>
        <p>
          <strong>Impact:</strong> Retries are useless and waste case
          execution time.
        </p>
        <p>
          <strong>Fix:</strong> Before strict mode retry, check{' '}
          <code>_caseContext.LastNavWarningUrlBefore</code>. If the current
          URL equals the previous step&apos;s NVR warning URL, mark as
          cascaded failure and skip retry — fail fast.
        </p>
      </Collapsible>

      <Collapsible title="B4 — AutoLockHealedStepsAsync is dead code (never called)">
        <p>
          <strong>Symptom:</strong> <code>AutoLockHealedStepsAsync</code> is
          defined in <code>BatchLockProcessor.cs</code> (L531) but{' '}
          <strong>never called</strong> by any caller. Grep for{' '}
          <code>.AutoLockHealedStepsAsync(</code> returns 0 call sites.
        </p>
        <p>
          <strong>Impact:</strong> The entire heal-lock promotion flow is
          disconnected. Healed scripts are never promoted to locked scripts,
          so next run may fail again on the same step.
        </p>
        <p>
          <strong>Fix:</strong> In <code>ClosedLoopService.cs</code> L141,
          after <code>AutoLockPassedStepsAsync</code>, add a call to{' '}
          <code>AutoLockHealedStepsAsync</code> with{' '}
          <code>healedStepNos</code> collected from{' '}
          <code>OrchestratorStepExecutor</code> retry-success branches.
        </p>
      </Collapsible>

      <Collapsible title="B5 — ClosedLoopService does not handle Recording status (FIXED)">
        <p>
          <strong>Symptom:</strong>{' '}
          <code>ClosedLoopService.cs</code> L112 only checks{' '}
          <code>RunStatus == Finished</code>. If a Recording-state case
          triggers <code>TryCloseLoopAsync</code> (e.g., Dify callback),
          it may be incorrectly marked as Finished.
        </p>
        <p>
          <strong>Impact:</strong> A case in interactive recording could be
          silently finalized while the user is still adding steps,
          corrupting the recorded sequence.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>ClosedLoopService.cs</code> L131-138{' '}
          <code>FinalizeAsync</code> explicitly checks{' '}
          <code>RunStatus == TestCaseRunStatus.Recording</code> and
          returns (skip closed-loop). Comment marks &quot;B5 fix: skip
          Finished + Recording states&quot;.
        </p>
        <p style={{ marginTop: 12 }}>
          <span
            style={{
              background: '#00a63e20',
              color: '#00a63e',
              padding: '4px 12px',
              borderRadius: 12,
              fontSize: 12,
              fontWeight: 600,
            }}
          >
            ✅ FIXED — ClosedLoopService skips Recording state
          </span>
        </p>
      </Collapsible>

      <Collapsible title="B6 — MODAL_NOT_OPENED_BUT_CLICKED silent false-pass (dom_delta=0 scenario) (FIXED)">
        <p>
          <strong>Symptom:</strong> Step N &quot;Click &apos;XXX&apos;
          button&quot; shows <code>passed</code>, but Step N+1 cannot find
          downstream elements. L1Verify classified as{' '}
          <code>MODAL_NOT_OPENED_BUT_CLICKED</code> (warning) — the click
          succeeded with partial side-effect (dom_delta&gt;0) but the
          modal did not open (intent misclassified as modal_trigger, but
          actually a direct-action button).
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>l1_verdict_engine.py</code> <code>_judge_modal_trigger</code>{' '}
          only had a <code>MODAL_NOT_OPENED_BUT_CLICKED</code> warning
          branch — when <code>script_action_ok=True +
          no_effect=True + dom_delta=0</code>, the click had zero
          side-effect (icon/disabled/covered element), but was still
          judged as warning, not failed.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>l1_verdict_engine.py</code>{' '}
          <code>_judge_modal_trigger</code> adds{' '}
          <code>MODAL_NOT_OPENED_ZERO_EFFECT</code> failed branch: when{' '}
          <code>script_action_ok=True + no_effect=True + dom_delta=0</code>
          , directly judge <code>failed</code> (no longer warning).
          Backend <code>OrchestratorStepExecutor.cs</code> L4811{' '}
          <code>l1IsRealFailure</code> adds{' '}
          <code>ModalNotOpenedZeroEffect</code>.
        </p>
        <p>
          <strong>Evidence:</strong> runGuid=597af1e2 Step25 &quot;Add
          Existing Locale&quot; false-pass → Step26 cascade failure.
        </p>
      </Collapsible>

      <Collapsible title="B7 — L1Verify whitelist downgrade caused Python failed to be misjudged as warning by C# (FIXED)">
        <p>
          <strong>Symptom:</strong> Python L1Verify judged{' '}
          <code>status=&quot;failed&quot;</code>, but C# backend treated
          it as warning — did not trigger recording, ClosedLoop marked
          Finished, recording panel disappeared.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>OrchestratorStepExecutor.cs</code> L4833 had a whitelist
          of root_cause values considered &quot;real failure&quot;.
          <code>NAV_NOT_TRIGGERED</code>, <code>WIZARD_STUCK</code>,{' '}
          <code>TAB_NOT_SWITCHED</code>, <code>INPUT_REJECTED</code> were
          missing from the whitelist → misjudged as warning → did not
          trigger recording → ClosedLoop marked Finished → recording
          panel disappeared.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>OrchestratorStepExecutor.cs</code> L4833{' '}
          <code>l1IsRealFailure = true</code> (delete whitelist). Python{' '}
          <code>playwright_manager.py</code> L723-724 only sets{' '}
          <code>_l1_root_cause</code> when{' '}
          <code>status==&quot;failed&quot;</code>, so C# L1 failure
          branch is always Python-judged failed. Only Python{' '}
          <code>status=&quot;warning&quot;</code> root_cause is treated
          as warning (e.g. <code>SPA_INPAGE_NO_URL_CHANGE</code>).
        </p>
        <p>
          <strong>Evidence:</strong> runGuid=5f46bce1 Step6{' '}
          <code>INPUT_REJECTED</code> → 1.8s later ClosedLoop marked
          Finished.
        </p>
        <p>
          <strong>Unit test:</strong>{' '}
          <code>test_b7_l1_is_real_failure.py</code> (16 tests, covers 7
          failed root_cause + 7 warning root_cause + closed-set guard +
          playwright_manager.py L723-724 contract).
        </p>
      </Collapsible>

      <Collapsible title="B8 — Recording panel auto-disappears after Complete (FIXED)">
        <p>
          <strong>Symptom:</strong> User clicked &quot;Complete&quot;,
          recording panel auto-disappeared immediately. User wanted to
          manually close it after reviewing.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>useRecordingPoller.ts</code> L264-292 detected{' '}
          <code>RecordingCompleted</code> and auto-called{' '}
          <code>setShowModal(false)</code> — closed the panel before the
          user could review.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>useRecordingPoller.ts</code> L264-292: when{' '}
          <code>RecordingCompleted</code> detected, no longer auto-call{' '}
          <code>setShowModal(false)</code>. Instead shows success message{' '}
          &quot;${`{steps.length}`} recorded step(s) inserted. Close the
          panel when ready.&quot; User manually closes.
        </p>
        <p>
          <strong>Unit test:</strong>{' '}
          <code>useRecordingPoller.complete.test.ts</code> (18 tests,
          source contract + enumeration assertion + 5 user-initiated
          close operations regression guard).
        </p>
      </Collapsible>

      <Collapsible title="B9 — Recorder drops framework-controlled <select> change events (FIXED)">
        <p>
          <strong>Symptom:</strong>{' '}
          <code>stop_recording</code> returned 0 steps → frontend showed
          &quot;Recording completed but no steps captured&quot;.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>recording_manager.py</code> L1073{' '}
          <code>if (!event.isTrusted) return;</code> dropped all
          non-trusted events. centrifuge_pricing &quot;Adjustor
          Type&quot; is a framework-controlled{' '}
          <code>&lt;select&gt;</code> (React/Vue controlled component):
          user clicks option → framework setState → re-renders{' '}
          <code>&lt;select&gt;</code> → framework dispatchEvent(new
          Event(&apos;change&apos;)) → isTrusted=false → dropped.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>recording_manager.py</code> L1073: added exception before{' '}
          <code>if (!event.isTrusted) return;</code> — when element is{' '}
          <code>&lt;select&gt;</code> AND event is <code>change</code>,
          allow <code>isTrusted=false</code> to pass.
        </p>
        <p>
          <strong>MCP log evidence:</strong>{' '}
          <code>[Recorder] DEBUG event_type=change is_trusted=False
          tag=select</code> but no RAW event.
        </p>
        <p>
          <strong>Unit test:</strong>{' '}
          <code>test_p_fix_controlled_select.py</code> (13 tests, JS
          source contract + 4 non-select element isTrusted=false still
          dropped regression guard).
        </p>
      </Collapsible>

      <Collapsible title="B10 — CrossStepAutoLink collects search input value + Python DOM fallback unconditionally reads search input causing filter mismatch (FIXED)">
        <p>
          <strong>Symptom:</strong> verify step reported &quot;Filter
          mismatch: N of N rows do not match filter criteria&quot; —
          search input value leaked into filter_tokens.
        </p>
        <p>
          <strong>Root Cause (two-layer):</strong>
        </p>
        <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            <strong>C# layer:</strong>{' '}
            <code>CrossStepAutoLink</code> collected all fill step values
            into <code>expected_values</code>, including the search input
            value (label contains &quot;search&quot;).
          </li>
          <li>
            <strong>Python layer (root cause):</strong>{' '}
            <code>verify_runtime.py.tpl</code> L2636-2682 DOM fallback{' '}
            <strong>unconditionally</strong> read search input value from
            DOM and added to <code>filter_tokens</code>, overriding
            C#&apos;s exclusion.
          </li>
        </ol>
        <p>
          <strong>Evidence:</strong> runGuid=f70235ca Step12 — C# log{' '}
          <code>expected_values=[50, Data Collection, 99, 101,
          test1aa]</code> (correctly excluded &quot;test&quot;), but
          Python log <code>filter_tokens=[&quot;50&quot;,&quot;Data
          Collection&quot;,&quot;99&quot;,&quot;101&quot;,&quot;test1aa&quot;,&quot;test&quot;]</code>{' '}
          (&quot;test&quot; came back from DOM).
        </p>
        <p>
          <strong>Fix chain:</strong>
        </p>
        <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            <code>OrchestratorModels.cs</code> adds{' '}
            <code>StepVariableLabels</code> field.
          </li>
          <li>
            <code>OrchestratorStepExecutor.cs</code> L1468-1473 captures
            label when storing step variables.
          </li>
          <li>
            <code>VerifyIntentBuilder.cs</code> L396-419{' '}
            <code>InjectCrossStepValues</code> adds{' '}
            <code>stepVariableLabels</code> parameter, excludes fill steps
            with label containing &quot;search&quot;/&quot;filter&quot;/
            &quot;find&quot;/&quot;query&quot;.
          </li>
          <li>
            <code>verify_runtime.py.tpl</code> L2636-2682 DOM fallback
            uses <code>if not _cross_step_values:</code> gate (when C#
            injects expected_values, do not read DOM).
          </li>
        </ol>
        <p>
          <strong>Unit tests:</strong>{' '}
          <code>test_p_fix_search_noise_filter.py</code> (16 tests, C#
          layer) + <code>test_p_fix_dom_fallback_gating.py</code> (11
          tests, Python layer).
        </p>
        <p>
          <strong>Lesson:</strong> filter_tokens is built in BOTH C# and
          Python layers. Changing one layer is overridden by the other —
          must look at the complete chain.
        </p>
      </Collapsible>

      <Collapsible title="B11 — audit_dom hardcodes .ant-*/.el-* selectors, does not consume project css_prefix semantic layer (FIXED)">
        <p>
          <strong>Symptom:</strong> audit_dom returned count=0 for all
          elements → diagnostic data all empty → Case Fail SOP could not
          locate the root cause.
        </p>
        <p>
          <strong>Root Cause:</strong> testing_coworker uses{' '}
          <code>prefixCls=&apos;ai-testing&apos;</code>, all{' '}
          <code>.ant-*</code> classes are rewritten to{' '}
          <code>.ai-testing-*</code>. But <code>audit_dom</code> still
          queried <code>.ant-select</code> → count=0 → all diagnostics
          empty.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>playwright_tools.py</code>{' '}
          <code>_build_inline_audit_js</code> adds{' '}
          <code>css_prefix</code> parameter. When project has{' '}
          <code>semantic_snapshot.css_prefix</code> (e.g.
          &quot;ai-testing&quot;), calls{' '}
          <code>_build_prefix_aware_audit_js</code> to generate{' '}
          <code>.{`{prefix}`}-select</code>/{' '}
          <code>.{`{prefix}`}-table</code> selectors, no longer
          hardcodes <code>.ant-select</code>/<code>.el-select</code>.
        </p>
        <p>
          <strong>Unit test:</strong>{' '}
          <code>test_p_fix_audit_prefix.py</code> (38 tests, covers
          prefix-aware generation + legacy fallback + dispatch logic + JS
          structure validation + multi-prefix parameterization).
        </p>
        <p>
          <strong>Lesson:</strong> diagnostic tools (audit_dom /
          collect_heal_signal) must also consume the semantic layer, not
          just executor templates.
        </p>
      </Collapsible>

      <Collapsible title="B12 — CSS prefix injection failure (__SEMANTIC_SNAPSHOT_JSON__ injected as {}) (FIXED)">
        <p>
          <strong>Symptom:</strong> MCP log shows{' '}
          <code>[CSS-Prefix] From snapshot: .ant-</code> (wrong, should
          be <code>.ai-testing-</code>) → all prefix-aware selectors
          fail.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>template_base.py</code> <code>ExecutorBase.build()</code>{' '}
          when <code>intent_json</code> missing <code>project</code>{' '}
          field, silently fell back to empty snapshot{' '}
          <code>{`{}`}</code>, causing{' '}
          <code>_css_prefix_from_snapshot({`{}`})</code> to return{' '}
          <code>.ant-</code> (legacy fallback).
        </p>
        <p>
          <strong>Fix:</strong> when <code>_project</code> is empty, call{' '}
          <code>action_codegen._detect_project(cls.CONTEXT)</code> to
          derive project from context name (e.g.
          &quot;testing_coworker_table&quot; →
          &quot;testing_coworker&quot;). Also adds{' '}
          <code>[InjectTrace]</code> diagnostic logs to 4 files in
          injection chain (action_codegen.py / template_base.py /
          base_executor.py / table_executor.py).
        </p>
        <p>
          <strong>Unit tests:</strong>{' '}
          <code>test_p0_semantic_snapshot_injection.py</code> (26 tests,
          covers 6 projects snapshot loading + prefix extraction +
          testing_coworker regression canary) +{' '}
          <code>test_p0_snapshot_diagnostics.py</code> (3 tests, covers
          diagnostic logs) + <code>test_p0_startup_validation.py</code>{' '}
          (11 tests, covers startup validation).
        </p>
        <p>
          <strong>Lesson:</strong> <code>get_semantic_snapshot()</code>{' '}
          returning correct data does not mean executor can get it — the
          injection chain can lose snapshot at every layer. Need
          end-to-end validation.
        </p>
      </Collapsible>

      <Collapsible title="B13 — antd Table scroll.y splits header/body into separate <table> causing verify_runtime to find 0-row table (FIXED)">
        <p>
          <strong>Symptom:</strong> verify step reported &quot;No data
          rows found in table for filter match&quot; — table had data,
          but verify scanned 0 rows.
        </p>
        <p>
          <strong>Root Cause:</strong> antd Table with <code>scroll.y</code>{' '}
          enabled splits the table into TWO{' '}
          <code>&lt;table&gt;</code> elements — header table (with{' '}
          <code>&lt;th&gt;</code>, 0 rows <code>&lt;tbody&gt;</code>) and
          body table (with <code>&lt;tbody&gt;</code> rows, 0{' '}
          <code>&lt;th&gt;</code>). The two tables are in{' '}
          <strong>different parent containers</strong>.
        </p>
        <p>
          Old <code>_locate_table</code> selector loop matched the first
          table (header), checked <code>tbody tr</code> count=0, looked
          for sibling table in same parent → failed (body is in different
          container), returned empty header table → verify reported
          &quot;No data rows found&quot;.
        </p>
        <p>
          <strong>Fix (two-layer):</strong>
        </p>
        <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            <code>shared_ui_helpers.py.tpl</code>{' '}
            <code>_locate_table_with_anchor</code>: after same-parent
            sibling lookup fails, walk ancestors depth 2-6 to find body
            table in shared container.
          </li>
          <li>
            <code>verify_runtime.py.tpl</code>{' '}
            <code>_locate_table()</code> selector loop: when{' '}
            <code>_body_rows == 0</code> and same-parent + ancestor walk
            both fail, <code>continue</code> to next selector instead of
            returning empty header table — lets last-resort &quot;most
            rows&quot; fallback select the table with most data rows.
          </li>
        </ol>
        <p>
          <strong>Evidence:</strong> runGuid=4736082d Step4 &quot;Search
          TestCase&quot; — before fix: &quot;No data rows found in
          table&quot; (0 rows scanned). After fix: &quot;Filter
          mismatch: 20 of 20 rows&quot; (20 rows scanned successfully,
          body table correctly located).
        </p>
        <p>
          <strong>Lesson:</strong> antd split-table puts header/body in
          different parent containers. Same-parent sibling lookup fails.
          Must walk ancestors to find shared container. More critically:
          when fallback lookup fails, should <code>continue</code>{' '}
          rather than return empty table, letting the last-resort
          fallback mechanism run.
        </p>
      </Collapsible>

      <Collapsible title="B14 — B10 Python DOM fallback gating defect: after C# excludes search label, Python re-reads search value from DOM (FIXED)">
        <p>
          <strong>Symptom:</strong> B10 fix was applied (C# + Python), but
          filter mismatch still occurred. Search input value still leaked
          into filter_tokens.
        </p>
        <p>
          <strong>Root Cause:</strong> B10 fix was two-layer (C# + Python),
          but Python gate <code>if not _cross_step_values:</code> is
          defective. When C# correctly excludes search label fill value
          (<code>expected_values=[]</code>), gate condition is true
          (<code>_cross_step_values</code> is empty), DOM fallback
          executes, re-reads search value from DOM and adds to
          filter_tokens — B10 C# fix bypassed.
        </p>
        <p>
          <code>if not _cross_step_values:</code> checks &quot;are there
          C# injected values&quot;, NOT &quot;is this a search
          use-case&quot; — when C# correctly excludes search values, the
          gate passes, Python reads search value back from DOM.
        </p>
        <p>
          <strong>Evidence:</strong> runGuid=4736082d Step4 — C# log{' '}
          <code>expected_values=[]</code> (correct exclusion), but Python
          log <code>filter_tokens=[&quot;TestCaseName&quot;]</code>{' '}
          (&quot;TestCaseName&quot; came back from DOM search input).
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>verify_runtime.py.tpl</code> DOM fallback removes search
          input reads (6 selectors like{' '}
          <code>.ant-input-search input</code> /{' '}
          <code>input[placeholder*=&quot;search&quot;]</code> all
          deleted), only retains filter dropdown reads
          (<code>.ant-select-selection-item</code> etc.). When
          filter_tokens is empty, uses <code>row_count_gte_1</code>{' '}
          fallback.
        </p>
        <p>
          <strong>Evidence:</strong> runGuid=f2a5cd47 Step4 — after fix{' '}
          <code>filter_tokens=[]</code>,{' '}
          <code>fallback=&quot;row_count_gte_1&quot;</code>,{' '}
          <code>row_count=21</code>, <code>status=&quot;passed&quot;</code>.
        </p>
        <p>
          <strong>Unit test:</strong>{' '}
          <code>test_b10_python_search_input_excluded.py</code> (7 tests,
          source contract: verifies 6 search input selectors NOT in DOM
          fallback block + filter dropdown selectors retained +
          row_count_gte_1 fallback retained + marker comment exists +
          real scenario regression).
        </p>
        <p>
          <strong>Lesson:</strong> when doing layered fixes (C# + Python),
          the Python layer gate condition must consider the state AFTER
          C# layer excludes. Correct approach: Python layer completely
          does not read search input (search input is a search condition,
          not recorded data).
        </p>
      </Collapsible>

      <Collapsible title="B15 — snapshot yaml table.row is bare selector causing _locate_row .first to hit antd Table measure-row (FIXED)">
        <p>
          <strong>Symptom:</strong> Step 3 click action timed out 5s —
          Playwright reported <code>Locator.click: Timeout 5000ms
          exceeded. waiting for locator(&apos;.ai-testing-table-tbody
          tr&apos;).first - locator resolved to &lt;tr
          aria-h...</code> (aria-hidden=true measure-row).
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>testing_coworker.yaml</code>{' '}
          <code>semantic_snapshot.table.row</code> field is{' '}
          <code>.ai-testing-table-tbody tr</code> (bare selector, no{' '}
          <code>:not()</code> filter). antd Table with scroll.y inserts a
          measure-row (height=0, aria-hidden=true, for column width
          calculation) at tbody top. <code>_locate_row</code> directly
          uses snapshot row selector,{' '}
          <code>page.locator(&quot;.ai-testing-table-tbody
          tr&quot;).first</code> hits measure-row instead of real data
          row → click 5s timeout (Playwright cannot click hidden
          elements).
        </p>
        <p>
          Note: <code>_TBODY_TR_NO_MEASURE_SEL</code> constant already had{' '}
          <code>:not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row)</code>{' '}
          filter, but <code>_locate_row</code> prioritizes snapshot row
          field, bypassing the constant.
        </p>
        <p>
          <strong>Fix (two-layer):</strong>
        </p>
        <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            <code>testing_coworker.yaml</code> <code>table.row</code>{' '}
            upgraded to{' '}
            <code>.ai-testing-table-tbody
            tr:not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row)</code>.
          </li>
          <li>
            <code>testing_coworker/table_template.py.tpl</code>{' '}
            <code>_locate_row</code> adds defensive upgrade logic
            (P-Fix-SnapshotRowUpgrade): when snapshot row is bare{' '}
            <code>...-table-tbody tr</code> (no <code>:not()</code>{' '}
            filter), auto-replace with{' '}
            <code>_TBODY_TR_NO_MEASURE_SEL</code>. Legacy snapshot yaml
            (not updated) also does not trigger the bug.
          </li>
        </ol>
        <p>
          <strong>Evidence:</strong> runGuid=426c9551 Step3 → after fix
          runGuid=9f365dd0 Step3 L1 PASSED, full case 4 steps all passed
          (<code>execution completed, 4 steps total, 4 passed, 0 failed,
          0 skipped, isSuccess=True</code>).
        </p>
        <p>
          <strong>Unit test:</strong>{' '}
          <code>test_p_fix_locate_row_measure_exclusion.py</code> (13
          tests, covers yaml regression guard + selector upgrade logic +
          already-filtered selector retained + empty snapshot fallback +
          multi-prefix parameterization + template marker contract).
        </p>
        <p>
          <strong>Lesson:</strong> snapshot selector fields cannot be
          blindly trusted — harness-generated yaml may lack{' '}
          <code>:not()</code> filters. Executor must have defensive
          upgrade logic. More critically: the{' '}
          <code>_TBODY_TR_NO_MEASURE_SEL</code> constant already had the
          filter, but <code>_locate_row</code> prioritized snapshot field
          and bypassed it, making the constant ineffective.
        </p>
      </Collapsible>

      {/* ════════════════════════════════════════════════════════════════
       *  Legacy Breakpoints (Historical Reference)
       *  ─────────────────────────────────────────────────────────────
       *  These breakpoints were captured before the B1-B15 numbering
       *  scheme was standardized in the Case Fail Diagnostic SOP rules.
       *  They are preserved here as historical reference — all are FIXED.
       *  The current B1-B15 numbering (above) is the authoritative
       *  source per .trae/rules/case-fail-diagnostic-sop.md.
       * ═════════════════════════════════════════════════════════════ */}
      <div
        style={{
          marginTop: 24,
          padding: '12px 16px',
          background: '#fafafa',
          border: '1px solid #e8e8e8',
          borderRadius: 8,
        }}
      >
        <div
          style={{
            fontSize: 14,
            fontWeight: 700,
            color: '#6b21a0',
            marginBottom: 8,
          }}
        >
          Legacy Breakpoints (Historical Reference)
        </div>
        <div style={{ fontSize: 12, color: '#666', lineHeight: 1.6 }}>
          The following breakpoints were captured before the B1-B15
          numbering was standardized. They are different from the
          rules&apos; B6-B9. Preserved for historical context — all are
          FIXED. The current B1-B15 numbering (above) is authoritative
          per the Case Fail Diagnostic SOP rules.
        </div>
      </div>

      <Collapsible title="Legacy B6 — L1VerdictEngine misclassifies Create button as MODAL_TRIGGER (FIXED, historical)">
        <p>
          <strong>Symptom:</strong> After clicking the &quot;Create&quot;
          button in centrifuge_pricing, L1 verify reported{' '}
          <code>root_cause=MODAL_NOT_OPENED intent=modal_trigger |
          modal_appeared=False</code> and failed the step, even though the
          modal was actually visible on screen.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>l1_verdict_engine.py</code> classified any button whose
          label matched the <code>MODAL_TRIGGER_BUTTONS</code> keyword
          list as &quot;modal-trigger intent&quot;. When a modal was
          already open, the same button click would be re-judged as
          &quot;should open another modal&quot; — a false positive.
        </p>
        <p>
          <strong>Fix:</strong> Added <code>has_modal_open</code> parameter
          to the L1 verdict function. When a modal is already open,
          MODAL_TRIGGER classification is suppressed. Unit tests:{' '}
          <code>test_b7_l1_verdict_fix.py</code>.
        </p>
        <p>
          <strong>Note:</strong> This fix alone was insufficient — combined
          with Legacy B7 (radix-ui modal detection) for full coverage.
        </p>
      </Collapsible>

      <Collapsible title="Legacy B7 — radix-ui / shadcn-dialog modal detection failure (FIXED, historical)">
        <p>
          <strong>Symptom:</strong> After Legacy B6 fix, centrifuge_pricing
          Step 7 &quot;Click the &apos;Create&apos; button&quot; still
          failed with <code>MODAL_NOT_OPENED</code>. All 6 HealSignal logs
          showed <code>HasModal=False(btns=0)</code> — modal detection
          completely silent.
        </p>
        <p>
          <strong>Root Cause:</strong> centrifuge_pricing uses{' '}
          <strong>radix-ui Dialog (shadcn-dialog)</strong>, not Ant
          Design <code>.ant-modal-wrap</code>. The{' '}
          <code>side_effect_detector.py</code> only had 3 selectors:
        </p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li><code>.ant-modal-wrap</code> — Ant Design (oneforma)</li>
          <li><code>.el-dialog</code> — Element UI</li>
          <li>
            <code>[role=&quot;dialog&quot;][aria-modal=&quot;true&quot;]</code>{' '}
            — W3C standard
          </li>
        </ul>
        <p>
          <strong>The catch:</strong> radix-ui Dialog does{' '}
          <strong>not</strong> write <code>aria-modal=&quot;true&quot;</code>{' '}
          (only <code>data-state=&quot;open&quot;</code>) — so the 3rd
          selector also missed. <code>modal_count=0</code> →{' '}
          <code>has_modal_open=False</code> → Legacy B6 fix never
          triggered.
        </p>
        <p>
          <strong>Fix:</strong>{' '}
          <code>side_effect_detector.py</code> L47-52: added 4 selectors
          for radix-ui/shadcn-dialog (<code>data-radix-dialog-content</code>,{' '}
          <code>role=dialog[data-state=open]</code>,{' '}
          <code>.shadcn-dialog</code>, <code>vaul-drawer</code>).
        </p>
      </Collapsible>

      <Collapsible title="Legacy B8 — CapabilityLearnedEntity missing TemplateHash column (FIXED, historical)">
        <p>
          <strong>Symptom:</strong> Every run, all 54 pre-sedimented
          capabilities were re-sedimented — log showed MISS for all
          records, even though they had matching IntentHintJson.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>CapabilityLearnedEntity</code> lacked the{' '}
          <code>TemplateHash</code> column. The fast-path matcher used
          template hash to detect &quot;template unchanged, can reuse
          pre-sedimented capability&quot; — without the column, every
          record looked stale.
        </p>
        <p>
          <strong>Fix:</strong> v6 P5: EF migration{' '}
          <code>AddTemplateHashToCapabilityLearned</code> (idempotent
          SQL). 54 existing records backfilled with{' '}
          <code>TemplateHash=&quot;&quot;</code> (empty = next run MISS →
          force re-sediment once, then stable).
        </p>
      </Collapsible>

      <Collapsible title="Legacy B9 — AutoJob slow SQL: SELECT * loading large Base64 fields (FIXED, historical)">
        <p>
          <strong>Symptom:</strong> AutoJob queries against{' '}
          <code>TestCaseRunHistoryEntity</code> took 18+ seconds on
          Azure SQL, exhausting the ADO.NET connection pool and
          blocking case scheduling.
        </p>
        <p>
          <strong>Root Cause:</strong>{' '}
          <code>PostTestCaseToAIAgentJob.cs</code> called{' '}
          <code>GetList(new TestCaseRunHistoryParam())</code> — a SELECT
          * that loaded three large Base64 fields:
        </p>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li><code>ActualResult</code> (1MB+ — full step-by-step evidence)</li>
          <li><code>TestStepComplete</code> (500KB+ — standardized step JSON with intent_hint)</li>
          <li><code>IssueSummary</code> (variable)</li>
        </ul>
        <p>
          For list/concurrency queries that only need run status + timing,
          these fields were never read but always loaded.
        </p>
        <p>
          <strong>Fix:</strong> New lightweight projection method{' '}
          <code>GetRunningLightListByProjectAsync(long? projectId,
          List&lt;TestCaseRunStatus&gt; runningStatuses)</code>:
        </p>
        <pre
          style={{
            background: '#f5f5f5',
            padding: 12,
            borderRadius: 4,
            fontSize: 12,
            overflow: 'auto',
          }}
        >
{`// .Select() projection — explicitly DO NOT include big Base64 fields
var lightweight = this.BaseRepository()
    .IQueryable(expression)
    .Select(a => new TestCaseRunHistoryEntity {
        Id = a.Id, TestCaseId = a.TestCaseId, RunGuid = a.RunGuid,
        RunStatus = a.RunStatus, RunResult = a.RunResult,
        StartRunTime = a.StartRunTime, EndRunTime = a.EndRunTime,
        BaseCreateTime = a.BaseCreateTime, BaseModifyTime = a.BaseModifyTime,
        ProjectId = a.ProjectId, SuiteId = a.SuiteId,
        // Explicitly DO NOT include ActualResult/TestStepComplete/IssueSummary
    })
    .ToList();`}
        </pre>
        <p>
          <strong>Three call sites updated:</strong>
        </p>
        <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            <code>PostTestCaseToAIAgentJob.cs</code> L215 — concurrency
            check (Running + Recording)
          </li>
          <li>
            <code>PostTestCaseToAIAgentJob.cs</code> L154 —{' '}
            <code>MarkStaleNoStartAsBlockedAsync</code> (NoStart sweep,
            cross-project → projectId=null)
          </li>
          <li>
            <code>StartupConsistencyCheckService.cs</code> L22 — startup
            consistency check
          </li>
        </ol>
        <p>
          <strong>Result:</strong> Azure SQL query time 18s+ →{' '}
          &lt;500ms. ADO.NET connection pool freed. AutoJob scheduling
          latency back to sub-second.
        </p>
        <p>
          <strong>Lesson:</strong> When a table has Base64 / large
          VARCHAR(MAX) fields, list/concurrency queries MUST use{' '}
          <code>.Select()</code> projection. Never call{' '}
          <code>GetList(param)</code> on tables with blob columns unless
          you genuinely need every column.
        </p>
      </Collapsible>

      {/* ════════════════════════════════════════════════════════════════
       *  Harness Fix System Knowledge Base (Cross-Reference)
       *  ─────────────────────────────────────────────────────────────
       *  The harness pipeline has its own fix system that runs at pipeline
       *  time (not runtime). When a case fails dry_run, the feedback_classifier
       *  classifies it into A-E + routing_error, and auto_healer attempts
       *  a fix or queues it for review. The knowledge base below is the
       *  SHARED source of truth between harness-time and runtime-time
       *  debugging — consult both this page AND the harness knowledge
       *  base when diagnosing routing-related failures.
       * ═════════════════════════════════════════════════════════════ */}
      <div
        style={{
          marginTop: 24,
          padding: '16px 20px',
          background: 'linear-gradient(135deg, #f0f5ff 0%, #e6f7ff 100%)',
          border: '1px solid #adc6ff',
          borderRadius: 8,
        }}
      >
        <div
          style={{
            fontSize: 15,
            fontWeight: 700,
            color: '#0958d9',
            marginBottom: 12,
            display: 'flex',
            alignItems: 'center',
            gap: 8,
          }}
        >
          <i className="fas fa-link" />
          Harness Fix System Knowledge Base (Cross-Reference)
        </div>
        <div style={{ fontSize: 13, color: '#333', lineHeight: 1.7 }}>
          <p style={{ margin: '0 0 8px 0' }}>
            The harness pipeline has its own fix system that runs at{' '}
            <strong>pipeline time</strong> (not runtime). When a case fails
            dry_run, <code>feedback_classifier.py</code> classifies it into
            A-E + routing_error (Class 9), and <code>auto_healer.py</code>{' '}
            attempts a fix or queues it for review. The knowledge base below
            is the <strong>shared source of truth</strong> between
            harness-time and runtime-time debugging.
          </p>
          <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#e6f7ff' }}>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #adc6ff' }}>
                  Knowledge File
                </th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #adc6ff' }}>
                  Purpose
                </th>
                <th style={{ padding: '6px 8px', textAlign: 'left', borderBottom: '1px solid #adc6ff' }}>
                  When to Consult
                </th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  <code>executor_routing_knowledge.py</code>
                </td>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  ACTION_AMBIGUITY_ZONE + ROUTING_RULES + ROUTING_ERROR_PATTERNS + FIX_DECISION_TREE
                </td>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  When &quot;Select not found&quot; or &quot;Unsupported target type&quot;
                  appears — root cause is routing, not locator
                </td>
              </tr>
              <tr>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  <code>feedback_classifier.py</code>
                </td>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  9-class failure classification (A-E + routing_error)
                </td>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  When Home Report → Pipeline Run Report → Section 11 shows failures
                </td>
              </tr>
              <tr>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  <code>auto_healer.py</code>
                </td>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  A-E heal dispatch + routing_error sub-branch (returns concrete fix suggestion)
                </td>
                <td style={{ padding: '6px 8px', borderBottom: '1px solid #e8e8e8' }}>
                  When <code>review_queue.json</code> has entries with{' '}
                  <code>action_taken=routing_layer_fix</code>
                </td>
              </tr>
              <tr>
                <td style={{ padding: '6px 8px' }}>
                  <code>cluster_fix_dispatcher.py</code>
                </td>
                <td style={{ padding: '6px 8px' }}>
                  Phase 8B scale-analysis: maps gap types to concrete fix targets (Pareto-sorted)
                </td>
                <td style={{ padding: '6px 8px' }}>
                  When prioritizing which fix to apply first across multiple failures
                </td>
              </tr>
            </tbody>
          </table>
          <p style={{ margin: '12px 0 0 0', fontSize: 12, color: '#666' }}>
            <strong>Consistency principle:</strong> The harness knowledge base
            and this TroubleShootSOP page must stay aligned. When a new
            breakpoint is added to the rules (B16+), update both:{' '}
            <code>executor_routing_knowledge.py</code> FIX_DECISION_TREE and the
            breakpoints table above. When a new routing pattern is discovered,
            add it to <code>ROUTING_ERROR_PATTERNS</code> in the knowledge base
            AND reference it in the relevant Step -1/0/4.x diagnostic flow.
          </p>
        </div>
      </div>

    </div>
  );
};

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: is_visible Fix Pattern
 * ═══════════════════════════════════════════════════════════════════════════ */
const IsVisiblePatternTab = () => (
  <div className={styles.section}>
    <div className={styles.sectionHeader}>
      <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
        <i className="fas fa-eye" />
      </div>
      <div>
        <div className={styles.sectionTitle}>
          is_visible False-Negative Fix Pattern
        </div>
        <div className={styles.sectionSubtitle}>
          For position:fixed / transform containers — already applied
        </div>
      </div>
    </div>

    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-exclamation-triangle" style={{ color: '#f5222d' }} />
        Root Cause
      </div>
      <div className={styles.cardBody}>
        Playwright&apos;s <code>is_visible()</code> depends on{' '}
        <code>offsetParent</code>. When the target element is inside a{' '}
        <code>position:fixed</code> or <code>transform</code> container,{' '}
        <code>offsetParent</code> is <code>null</code>, causing{' '}
        <code>is_visible()</code> to incorrectly return <code>false</code> even
        though the element is actually visible on the screen.
      </div>
    </div>

    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-check-circle" style={{ color: '#00a63e' }} />
        Fix Pattern
      </div>
      <div className={styles.cardBody}>
        <p>
          In every priority branch of <code>_locate_page_button</code> and{' '}
          <code>_locate_page_link</code>, when{' '}
          <code>is_visible()=false</code>, fall back to{' '}
          <code>count()&gt;0</code> — if the element exists in the DOM, return
          the locator anyway and let <code>_click_with_spa_wait</code>{' '}
          handle it via <code>force: true</code>.
        </p>
        <pre
          style={{
            background: '#0a1628',
            color: '#e6e6e6',
            padding: 16,
            borderRadius: 8,
            overflowX: 'auto',
            fontSize: 13,
            marginTop: 12,
          }}
        >
{`try:
    _btn = page.locator(f".el-button:has-text('{button_text}')").first
    if await _btn.is_visible(timeout=1000):
        return _btn
    # P-Fix: is_visible false-negative (position:fixed / transform container)
    # count>0 fallback — let force click handle it
    if await _btn.count() > 0:
        return _btn
except Exception:
    pass`}
        </pre>
      </div>
    </div>

    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-folder-check" style={{ color: '#0066ff' }} />
        Applied Files
      </div>
      <div className={styles.cardBody}>
        <table
          style={{
            width: '100%',
            borderCollapse: 'collapse',
            fontSize: 14,
            marginTop: 8,
          }}
        >
          <thead>
            <tr style={{ background: '#f0f5ff' }}>
              <th style={{ padding: '10px', textAlign: 'left' }}>Project</th>
              <th style={{ padding: '10px', textAlign: 'left' }}>Template File</th>
              <th style={{ padding: '10px', textAlign: 'left' }}>Status</th>
            </tr>
          </thead>
          <tbody>
            <tr style={{ borderBottom: '1px solid #eef2f6' }}>
              <td style={{ padding: '10px' }}>OneForma</td>
              <td style={{ padding: '10px' }}>
                <code>
                  projects/oneforma/templates/page_template.py.tpl
                </code>
              </td>
              <td style={{ padding: '10px' }}>
                <span style={{ color: '#00a63e', fontWeight: 600 }}>
                  ✅ Applied
                </span>
              </td>
            </tr>
            <tr style={{ borderBottom: '1px solid #eef2f6' }}>
              <td style={{ padding: '10px' }}>Flow</td>
              <td style={{ padding: '10px' }}>
                <code>projects/flow/templates/page_template.py.tpl</code>
              </td>
              <td style={{ padding: '10px' }}>
                <span style={{ color: '#00a63e', fontWeight: 600 }}>
                  ✅ Applied
                </span>
              </td>
            </tr>
            <tr>
              <td style={{ padding: '10px' }}>UPS</td>
              <td style={{ padding: '10px' }}>
                <code>projects/ups/templates/page_template.py.tpl</code>
              </td>
              <td style={{ padding: '10px' }}>
                <span style={{ color: '#00a63e', fontWeight: 600 }}>
                  ✅ Applied
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
);

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: Honest Audit — Phase 1 完整审计与 Phase 2 规划
 *  回答用户的灵魂拷问：
 *    1. find 阶段的 timeout 是不是我加的？
 *    2. find/do 是不是瞎琢磨？
 *    3. O(N×timeout) 还存在吗？
 *    4. find/do 真正解决了问题吗？
 * ═══════════════════════════════════════════════════════════════════════════ */
const HonestAuditTab = () => (
  <div className={styles.section}>
    <div className={styles.sectionHeader}>
      <i className="fas fa-search" style={{ marginRight: 8 }} />
      <h2>Honest Audit — Phase 1 完整审计与 Phase 2 规划</h2>
    </div>
    <div className={styles.sectionBody}>
      <h3>Q1: find 阶段的 timeout 是不是我加的？</h3>
      <p><strong>不是。</strong> 这是历史遗留反模式。铁证：代码里有大量 <code># P1-Perf: is_visible timeout 2000ms → 1000ms</code> 和 <code># P1-Perf2: is_visible timeout 1500ms → 800ms</code> 注释 — 说明之前就有人知道 timeout 太长，但只能想到"减小数值"（症状层面治疗）。find/do 攻击的是根因：<strong>find 阶段根本不该 wait</strong>。</p>

      <h3>Q2: find/do 是不是瞎琢磨？</h3>
      <p><strong>不是，但 Phase 1 实施不完整。</strong> 数据：</p>
      <ul>
        <li>全代码库 <strong>181</strong> 处 <code>is_visible/wait_for(timeout=)</code> 调用</li>
        <li>Phase 1 只转了 <strong>~85</strong> 处（<code>_locate_*</code> 函数）</li>
        <li><strong>剩余 131 处</strong>里藏着同质问题：
          <ul>
            <li><code>__exec__</code> 主体的 tab/input 优先级链还在用 <code>is_visible(timeout=1500)</code> 做存在性探测</li>
            <li>21 处 <code>scroll_into_view_if_needed(timeout=2000)</code> 串行累加</li>
            <li>15 处硬编码 <code>asyncio.sleep(0.2-0.5)</code> — O(N×sleep) 同质问题</li>
          </ul>
        </li>
      </ul>

      <h3>Q3: O(N×timeout) 还存在吗？</h3>
      <p><strong>存在。</strong> 你的直觉完全正确。find/do 解决了 <code>_locate_*</code> 函数的问题，但同质反模式还藏在 3 个地方。这就是为什么"感觉还是慢"。</p>

      <h3>Q4: find/do 真正解决了问题吗？</h3>
      <p><strong>解决了根因，但 Phase 1 只解决了一半。</strong> 真正的洞察是：</p>
      <ul>
        <li><strong>任何</strong>用 <code>wait_for(state=)</code> 做存在性探测都是 bug</li>
        <li><code>count()</code> 快照是修复</li>
        <li>适用于：<code>is_visible(timeout=)</code>、<code>wait_for_selector(timeout=)</code>、<code>expect().to_be_visible(timeout=)</code></li>
      </ul>
      <p>Phase 1 只攻了 <code>_locate_*</code>，Phase 2 攻剩下 3 个 hotspot。</p>

      <h3>Phase 2 执行结果</h3>
      <table style={{ width: '100%', borderCollapse: 'collapse', margin: '12px 0' }}>
        <thead>
          <tr style={{ background: '#f0f0f0' }}>
            <th style={{ padding: '8px', border: '1px solid #ddd', textAlign: 'left' }}>Phase</th>
            <th style={{ padding: '8px', border: '1px solid #ddd', textAlign: 'left' }}>攻击目标</th>
            <th style={{ padding: '8px', border: '1px solid #ddd', textAlign: 'left' }}>数量</th>
            <th style={{ padding: '8px', border: '1px solid #ddd', textAlign: 'left' }}>预期收益</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>P1</strong></td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><code>__exec__</code> 优先级链 is_visible</td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>page: 14 + table: 20 + form: 47 + modal: 7 = <strong>88 处</strong></td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>tab/input 步骤提速 ~10s</td>
          </tr>
          <tr>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>P2</strong></td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>scroll_into_view_if_needed timeout</td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>15 处</strong> (2000ms → 500ms)</td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>表格步骤提速 ~30s worst case</td>
          </tr>
          <tr>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>P3</strong></td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>asyncio.sleep 硬编码</td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>9 处</strong> 减半</td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>导航步骤提速 ~2s</td>
          </tr>
          <tr>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>P4</strong></td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>_click_with_spa_wait URL 短路</td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}><strong>1 函数</strong></td>
            <td style={{ padding: '8px', border: '1px solid #ddd' }}>失败步骤提速 ~10s</td>
          </tr>
        </tbody>
      </table>

      <h3>核心原则（永不遗忘）</h3>
      <div style={{ background: '#fffbe6', border: '1px solid #ffe58f', padding: '12px', borderRadius: '4px', margin: '12px 0' }}>
        <p style={{ margin: 0 }}><strong>find 阶段用 <code>count()</code> 快照，do 阶段用 <code>wait_for(state=)</code> 等待。</strong></p>
        <p style={{ margin: '8px 0 0' }}>任何在 find 阶段使用 <code>is_visible(timeout=N)</code> 做存在性探测的代码都是反模式，必须改为 <code>count() &gt; 0</code>。例外：skeleton gate、do-phase actionability check（赋值给变量）。</p>
      </div>

      <h3>完整 Spec 文档</h3>
      <p>详见 <code>docs/spec/MCPPlaywright-FindDoPhaseSplit-Phase2-Spec.md</code></p>
    </div>
  </div>
);

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: Restart Commands
 * ═══════════════════════════════════════════════════════════════════════════ */
const RestartCommandsTab = () => (
  <div className={styles.section}>
    <div className={styles.sectionHeader}>
      <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
        <i className="fas fa-power-off" />
      </div>
      <div>
        <div className={styles.sectionTitle}>Service Restart Commands</div>
        <div className={styles.sectionSubtitle}>
          Check port occupancy before restart — only restart the affected
          service
        </div>
      </div>
    </div>

    <Collapsible title="MCP Server (port 8002)" defaultOpen>
      <pre
        style={{
          background: '#0a1628',
          color: '#e6e6e6',
          padding: 16,
          borderRadius: 8,
          overflowX: 'auto',
          fontSize: 13,
        }}
      >
{`# Find and kill the old process
netstat -ano | findstr :8002
Stop-Process -Id <PID> -Force

# Start the new process
cd d:\\EDGE\\AI\\codenew\\CN_Digital_AITesting_MCPPlaywrightCMP
python main.py`}
      </pre>
      <p style={{ marginTop: 12, color: '#6b7280', fontSize: 13 }}>
        <i className="fas fa-info-circle" style={{ marginRight: 6 }} />
        Restart the MCP Server after modifying:{' '}
        <code>nl_tools_registry.py</code>, <code>oneforma_tools.py</code>,{' '}
        <code>flow_tools.py</code>, <code>playwright_manager.py</code>,{' '}
        <code>login/*.py</code>, <code>project_handlers/*.py</code>.
      </p>
    </Collapsible>

    <Collapsible title="Backend (port 5001)">
      <pre
        style={{
          background: '#0a1628',
          color: '#e6e6e6',
          padding: 16,
          borderRadius: 8,
          overflowX: 'auto',
          fontSize: 13,
        }}
      >
{`# Check port occupancy
netstat -ano | findstr :5001

# If occupied, kill the old process
Stop-Process -Id <PID> -Force

# Start
cd d:\\EDGE\\AI\\codenew\\cn_digital_aitesting_mcpplaywright\\YiSha.Web\\YiSha.Admin.WebApi
dotnet run`}
      </pre>
      <p style={{ marginTop: 12, color: '#6b7280', fontSize: 13 }}>
        <i className="fas fa-info-circle" style={{ marginRight: 6 }} />
        Restart the backend after modifying any C# file under{' '}
        <code>YiSha.Business/AIMCPPlaywright</code> or{' '}
        <code>YiSha.WebApi/Controllers</code>.
      </p>
    </Collapsible>

    <Collapsible title="Frontend (port 5173)">
      <pre
        style={{
          background: '#0a1628',
          color: '#e6e6e6',
          padding: 16,
          borderRadius: 8,
          overflowX: 'auto',
          fontSize: 13,
        }}
      >
{`netstat -ano | findstr :5173
cd d:\\EDGE\\AI\\codenew\\CN_Digital_AITesting_MCPPlaywrightWeb
npm run dev`}
      </pre>
      <p style={{ marginTop: 12, color: '#6b7280', fontSize: 13 }}>
        <i className="fas fa-info-circle" style={{ marginRight: 6 }} />
        Frontend hot-reload is enabled — most code changes take effect
        automatically. Only restart after modifying{' '}
        <code>.env.uat-flow</code> or installing new dependencies.
      </p>
    </Collapsible>

    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-exclamation-circle" style={{ color: '#f5222d' }} />
        Service Guarantee (Highest Priority)
      </div>
      <div className={styles.cardBody}>
        <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
          <li>
            The three services (frontend 5173, backend 5001, MCP 8002) MUST
            stay online at all times.
          </li>
          <li>
            Before any restart, verify the current service status. After
            restart, immediately verify port listening.
          </li>
          <li>
            When fixing code, only restart the affected service — do not
            interrupt the others.
          </li>
        </ul>
      </div>
    </div>
  </div>
);

/* ═══════════════════════════════════════════════════════════════════════════
 *  Tab: Find/Do Phase Split
 *
 *  Expert-review conclusion: find 链是 O(N×timeout) 而非 O(N)。
 *  Split find (no-wait count probes) from do (Playwright auto-wait).
 *  Spec: docs/spec/MCPPlaywright-FindDoPhaseSplit-Spec.md
 * ═══════════════════════════════════════════════════════════════════════════ */
const FindDoSplitTab = () => (
  <div className={styles.section}>
    <div className={styles.sectionHeader}>
      <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
        <i className="fas fa-code-branch" />
      </div>
      <div>
        <div className={styles.sectionTitle}>Find/Do Phase Split</div>
        <div className={styles.sectionSubtitle}>
          20-expert review (10 Playwright + 10 cross-framework) · 17/20 support
          · spec doc ready
        </div>
      </div>
    </div>

    {/* ─── Hero Quote ─── */}
    <div
      style={{
        background: 'linear-gradient(135deg, #fff7e6 0%, #fff1f0 100%)',
        borderLeft: '4px solid #fa8c16',
        padding: '16px 20px',
        borderRadius: 8,
        margin: '16px 0',
      }}
    >
      <div
        style={{
          color: '#d46b08',
          fontSize: 11,
          fontWeight: 700,
          letterSpacing: 1,
          marginBottom: 6,
        }}
      >
        <i className="fas fa-quote-left" style={{ marginRight: 6 }} />
        EXPERT REVIEW CONCLUSION
      </div>
      <p
        style={{
          color: '#1f1f1f',
          fontSize: 15,
          lineHeight: 1.7,
          margin: 0,
          fontWeight: 500,
        }}
      >
        用户的观察是正确的。当前 find 链是{' '}
        <code
          style={{
            background: '#fa8c16',
            color: '#fff',
            padding: '2px 6px',
            borderRadius: 3,
            fontSize: 13,
          }}
        >
          O(N×timeout)
        </code>{' '}
        而非{' '}
        <code
          style={{
            background: '#52c41a',
            color: '#fff',
            padding: '2px 6px',
            borderRadius: 3,
            fontSize: 13,
          }}
        >
          O(N)
        </code>
        。分离后 find 阶段 &lt; 100ms，do 阶段交给 Playwright auto-wait，整体可
        节省 60-80% 步骤耗时。
      </p>
      <div
        style={{
          color: '#8c8c8c',
          fontSize: 12,
          marginTop: 8,
        }}
      >
        — P5 Performance Engineer, 20-expert panel
      </div>
    </div>

    {/* ─── Current Problem ─── */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i
          className="fas fa-exclamation-triangle"
          style={{ color: '#f5222d' }}
        />
        Current Problem: find 阶段累计等待
      </div>
      <p style={{ color: '#595959', lineHeight: 1.7 }}>
        Template 的 <code>_locate_page_button</code> 等 find 函数把{' '}
        <code>is_visible(timeout=N)</code> 当存在性探测用，7 个 priority
        串行累加：
      </p>
      <table
        style={{
          width: '100%',
          borderCollapse: 'collapse',
          margin: '12px 0',
          fontSize: 13,
        }}
      >
        <thead>
          <tr style={{ background: '#fafafa' }}>
            <th
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'left',
              }}
            >
              Priority
            </th>
            <th
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'left',
              }}
            >
              Wait call
            </th>
            <th
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'right',
              }}
            >
              Worst-case
            </th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>P0 snap_btn</td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              <code>is_visible(timeout=800)</code>
            </td>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'right',
              }}
            >
              0.8s
            </td>
          </tr>
          <tr>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              P0 modal (4 sel × 3.5s)
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              <code>is_visible(timeout=1000)</code> cascade
            </td>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'right',
                color: '#f5222d',
                fontWeight: 600,
              }}
            >
              ~14s
            </td>
          </tr>
          <tr>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              P1 get_by_role
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              <code>is_visible(timeout=1500)</code>
            </td>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'right',
              }}
            >
              +1.5s
            </td>
          </tr>
          <tr>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              P2 / P2.5 / P3
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              <code>is_visible(timeout=500-1000)</code>
            </td>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'right',
              }}
            >
              +5.5s
            </td>
          </tr>
          <tr style={{ background: '#fff1f0' }}>
            <td
              style={{
                padding: 8,
                border: '1px solid #ffa39e',
                fontWeight: 700,
              }}
              colSpan={2}
            >
              Worst-case per find call (element absent)
            </td>
            <td
              style={{
                padding: 8,
                border: '1px solid #ffa39e',
                textAlign: 'right',
                fontWeight: 700,
                color: '#f5222d',
              }}
            >
              ~20s
            </td>
          </tr>
        </tbody>
      </table>
      <p style={{ color: '#595959', lineHeight: 1.7 }}>
        25 步骤 × 30% fallback ≈{' '}
        <strong style={{ color: '#f5222d' }}>浪费 150 秒</strong> 在纯 wait
        timeout 上。
      </p>
    </div>

    {/* ─── Target Architecture ─── */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-bullseye" style={{ color: '#52c41a' }} />
        Target: Find/Do Two-Phase Split
      </div>
      <pre
        style={{
          background: '#0a1628',
          color: '#e6e6e6',
          padding: 16,
          borderRadius: 8,
          overflowX: 'auto',
          fontSize: 12,
          lineHeight: 1.6,
        }}
      >
{`┌─────────────────────────────────────────────────────────────┐
│  FIND PHASE  (no waits, snapshot probes via count())        │
│  ───────────────────────────────────────────────────         │
│  1. wait_for_load_state("domcontentloaded", timeout=2000)   │
│     ── one-shot, gates async render                          │
│  2. skeleton check (if present, wait_for hidden)             │
│     ── necessary wait, loading not done                      │
│  3. for priority in priorities:                              │
│        if await locator.count() > 0:  ← instant             │
│            return locator                                     │
│  4. (optional) sleep(0.1) + retry once (Vue nextTick)        │
│  5. return None                                               │
└─────────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────────┐
│  DO PHASE  (Playwright auto-wait retained)                  │
│  ───────────────────────────────────────────────────         │
│  • click(timeout=FAST_TIMEOUT)  ← actionability auto-wait   │
│  • fill(timeout=FAST_TIMEOUT)                                │
│  • sleep(0.3) post-click  ← SPA route switch (physical)     │
│  • sleep(0.5) post-hover  ← CSS transition (physical)       │
└─────────────────────────────────────────────────────────────┘`}
      </pre>
    </div>

    {/* ─── Must-keep vs May-remove ─── */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-balance-scale" style={{ color: '#1890ff' }} />
        Wait Audit: Keep vs Remove
      </div>
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 280 }}>
          <div
            style={{
              color: '#52c41a',
              fontWeight: 700,
              marginBottom: 8,
              fontSize: 13,
            }}
          >
            <i className="fas fa-check-circle" /> KEEP (do-phase physical)
          </div>
          <ul style={{ paddingLeft: 20, lineHeight: 1.9, fontSize: 13 }}>
            <li>
              <code>sleep(0.5)</code> post-hover — CSS tooltip transition
            </li>
            <li>
              <code>sleep(0.3)</code> post-click — SPA route switch
            </li>
            <li>
              <code>wait_for(state="hidden")</code> skeleton — loading done
            </li>
            <li>
              <code>click(timeout=FAST_TIMEOUT)</code> — Playwright auto-wait
            </li>
          </ul>
        </div>
        <div style={{ flex: 1, minWidth: 280 }}>
          <div
            style={{
              color: '#f5222d',
              fontWeight: 700,
              marginBottom: 8,
              fontSize: 13,
            }}
          >
            <i className="fas fa-times-circle" /> REMOVE (find-phase redundant)
          </div>
          <ul style={{ paddingLeft: 20, lineHeight: 1.9, fontSize: 13 }}>
            <li>
              <code>is_visible(timeout=800)</code> P0 snap_btn → use count()
            </li>
            <li>
              <code>is_visible(timeout=1000/1500)</code> priority chain → use
              count()
            </li>
            <li>
              <code>is_visible(timeout=500)</code> candidates → use count()
            </li>
            <li>
              <code>wait_for_load_state("networkidle")</code> — SPA incompatible
            </li>
          </ul>
        </div>
      </div>
    </div>

    {/* ─── How It Works (原理) ─── */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-microscope" style={{ color: '#1890ff' }} />
        How It Works: Why count() Beats is_visible(timeout=)
      </div>

      <p style={{ color: '#595959', lineHeight: 1.7, marginBottom: 16 }}>
        核心问题：模板把 <code>is_visible(timeout=N)</code> 当作"探测元素是否存在"用，
        这是反模式。下面解释为什么 <code>count()</code> 更快且同样可靠。
      </p>

      {/* ─── 1. 本质区别 ─── */}
      <div
        style={{
          background: '#f6f8fa',
          border: '1px solid #e1e4e8',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#1890ff',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-cogs" style={{ marginRight: 6 }} />
          1. 内部实现本质区别
        </div>
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 320 }}>
            <div
              style={{
                color: '#f5222d',
                fontWeight: 600,
                marginBottom: 6,
                fontSize: 12,
              }}
            >
              ❌ is_visible(timeout=N) — 循环等待
            </div>
            <pre
              style={{
                background: '#fff1f0',
                border: '1px solid #ffa39e',
                padding: 12,
                borderRadius: 4,
                fontSize: 11,
                lineHeight: 1.5,
                margin: 0,
                overflowX: 'auto',
              }}
            >
{`while (now < start + N):
  snapshot = evaluate("isVisible(...)")
  if snapshot.visible: return True
  sleep(100ms)  ← 每 100ms 重试
return False  ← 超时返回

元素不存在时: 循环 N/100 次, 耗时 N ms
元素存在时:   第一次 snapshot 命中, ~50ms`}
            </pre>
          </div>
          <div style={{ flex: 1, minWidth: 320 }}>
            <div
              style={{
                color: '#52c41a',
                fontWeight: 600,
                marginBottom: 6,
                fontSize: 12,
              }}
            >
              ✅ count() — 即时快照
            </div>
            <pre
              style={{
                background: '#f6ffed',
                border: '1px solid #b7eb8f',
                padding: 12,
                borderRadius: 4,
                fontSize: 11,
                lineHeight: 1.5,
                margin: 0,
                overflowX: 'auto',
              }}
            >
{`snapshot = evaluate("querySelectorAll")
return snapshot.length

无论元素是否存在: 1 次 evaluate, ~5-50ms
不循环, 不等待, 不超时`}
            </pre>
          </div>
        </div>
      </div>

      {/* ─── 2. 为什么 find 用 count 就够 ─── */}
      <div
        style={{
          background: '#f6f8fa',
          border: '1px solid #e1e4e8',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#1890ff',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-link" style={{ marginRight: 6 }} />
          2. 为什么 find 用 count() 就够？— click() 自带 auto-wait
        </div>
        <p
          style={{
            color: '#595959',
            lineHeight: 1.7,
            margin: '0 0 8px 0',
            fontSize: 13,
          }}
        >
          Playwright 的 <code>click()</code> 内置 5 步 actionability auto-wait，
          会自己等元素可交互。所以 find 阶段只要返回 locator（哪怕元素还没
          visible），do 阶段 <code>click()</code> 会自己等。
        </p>
        <pre
          style={{
            background: '#0a1628',
            color: '#e6e6e6',
            padding: 12,
            borderRadius: 4,
            fontSize: 11,
            lineHeight: 1.5,
            overflowX: 'auto',
          }}
        >
{`Playwright click() auto-wait 流程:
  1. 等元素 attached to DOM        ← find 用 count() 已保证
  2. 等元素 visible (CSS opacity)  ← click 自己等
  3. 等元素 stable (不在动画中)    ← click 自己等
  4. 等元素 enabled (非 disabled)  ← click 自己等
  5. 等元素 receives events (无遮挡) ← click 自己等
  6. 执行 click

→ find 阶段返回 locator → click() 接力 auto-wait → 点击成功
→ find 不需要预先等 visible, 那是 click 的职责`}
        </pre>
      </div>

      {/* ─── 3. 完整流程图 ─── */}
      <div
        style={{
          background: '#f6f8fa',
          border: '1px solid #e1e4e8',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#1890ff',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-sitemap" style={{ marginRight: 6 }} />
          3. 完整 Step 执行流程（Find → Do）
        </div>
        <pre
          style={{
            background: '#0a1628',
            color: '#e6e6e6',
            padding: 14,
            borderRadius: 6,
            fontSize: 11,
            lineHeight: 1.55,
            overflowX: 'auto',
          }}
        >
{`__exec__() 主体
  │
  ├── FIND 阶段 (_locate_page_button)
  │   │
  │   ├─ Step 1: domcontentloaded (≤2s, 一次性)
  │   │    └─ 兜底异步渲染, 不循环
  │   │
  │   ├─ Step 2: skeleton gate (必要等待)
  │   │    └─ if skeleton.count() > 0:
  │   │         wait_for(state="hidden")  ← loading 未完成 find 无意义
  │   │
  │   ├─ Step 3: Priority chain — ALL count() probes
  │   │    ┌─────────────────────────────────────────┐
  │   │    │ P0: snap_btn.count() > 0?      → 0ms    │
  │   │    │ P0: modal.count() > 0?         → 0ms    │
  │   │    │ P1: get_by_role.count() > 0?   → 0ms    │
  │   │    │ P1.5: ant-btn-primary.count()? → 0ms    │
  │   │    │ P2: ant-btn.count() > 0?       → 0ms    │
  │   │    │ P3: el-button.count() > 0? (HIT) → 0ms  │
  │   │    │ P4-P7: fallback count()        → 0ms    │
  │   │    └─────────────────────────────────────────┘
  │   │    └─ 命中即 return locator (不 wait visible)
  │   │
  │   ├─ Step 4: sleep(0.1) + retry P1/P3/P5  ← Vue nextTick
  │   │
  │   └─ return locator | None
  │
  ↓
  │
  ├── DO 阶段 (_click_with_spa_wait)
  │   │
  │   ├─ click(timeout=FAST_TIMEOUT)
  │   │    └─ Playwright auto-wait 5 步 (见上方)
  │   │    └─ 实际执行 click
  │   │
  │   ├─ sleep(0.3)  ← SPA route switch (physical)
  │   └─ sleep(0.5)  ← hover tooltip CSS transition (physical)
  │
  └─ return result (含 _l1_verify)`}
        </pre>
      </div>

      {/* ─── 4. Before vs After 数据对比 ─── */}
      <div
        style={{
          background: '#f6f8fa',
          border: '1px solid #e1e4e8',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#1890ff',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-chart-bar" style={{ marginRight: 6 }} />
          4. Before vs After — 耗时对比
        </div>
        <table
          style={{
            width: '100%',
            borderCollapse: 'collapse',
            fontSize: 12,
          }}
        >
          <thead>
            <tr style={{ background: '#fafafa' }}>
              <th
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'left',
                }}
              >
                场景
              </th>
              <th
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                }}
              >
                Before (is_visible timeout)
              </th>
              <th
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                }}
              >
                After (count)
              </th>
              <th
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                }}
              >
                节省
              </th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
                元素不存在（最坏）
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  color: '#f5222d',
                }}
              >
                ~20s
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  color: '#52c41a',
                }}
              >
                ~100ms
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  fontWeight: 700,
                  color: '#52c41a',
                }}
              >
                200×
              </td>
            </tr>
            <tr>
              <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
                元素存在，P0 命中
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                }}
              >
                ~0.8s
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  color: '#52c41a',
                }}
              >
                &lt; 100ms
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  fontWeight: 700,
                  color: '#52c41a',
                }}
              >
                8×
              </td>
            </tr>
            <tr>
              <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
                元素存在，P3 命中（典型）
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  color: '#f5222d',
                }}
              >
                ~18s
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  color: '#52c41a',
                }}
              >
                ~2s
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #e8e8e8',
                  textAlign: 'right',
                  fontWeight: 700,
                  color: '#52c41a',
                }}
              >
                9×
              </td>
            </tr>
            <tr style={{ background: '#e6f7ff' }}>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #91d5ff',
                  fontWeight: 700,
                }}
                colSpan={3}
              >
                Case 2 (25 steps, 30% fallback 估算)
              </td>
              <td
                style={{
                  padding: 8,
                  border: '1px solid #91d5ff',
                  textAlign: 'right',
                  fontWeight: 700,
                  color: '#1890ff',
                }}
              >
                节省 ~150s
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      {/* ─── 5. Keep vs Remove ─── */}
      <div
        style={{
          background: '#f6f8fa',
          border: '1px solid #e1e4e8',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#1890ff',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />
          5. 哪些 wait 保留，哪些移除？
        </div>
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 280 }}>
            <div
              style={{
                color: '#52c41a',
                fontWeight: 700,
                marginBottom: 6,
                fontSize: 12,
              }}
            >
              <i className="fas fa-check-circle" /> KEEP（do-phase 物理等待）
            </div>
            <ul
              style={{
                paddingLeft: 20,
                lineHeight: 1.8,
                fontSize: 12,
                margin: 0,
              }}
            >
              <li>
                <code>click(timeout=FAST_TIMEOUT)</code> — Playwright auto-wait
              </li>
              <li>
                <code>sleep(0.3)</code> post-click — SPA route switch
              </li>
              <li>
                <code>sleep(0.5)</code> post-hover — CSS tooltip transition
              </li>
              <li>
                <code>wait_for(state="hidden")</code> skeleton — loading 完成
              </li>
              <li>
                <code>domcontentloaded</code> 一次性 — 异步渲染兜底
              </li>
            </ul>
          </div>
          <div style={{ flex: 1, minWidth: 280 }}>
            <div
              style={{
                color: '#f5222d',
                fontWeight: 700,
                marginBottom: 6,
                fontSize: 12,
              }}
            >
              <i className="fas fa-times-circle" /> REMOVE（find-phase 冗余等待）
            </div>
            <ul
              style={{
                paddingLeft: 20,
                lineHeight: 1.8,
                fontSize: 12,
                margin: 0,
              }}
            >
              <li>
                <code>is_visible(timeout=800)</code> P0 snap_btn
              </li>
              <li>
                <code>is_visible(timeout=1000/1500)</code> priority chain
              </li>
              <li>
                <code>is_visible(timeout=500)</code> candidates 遍历
              </li>
              <li>
                <code>wait_for_load_state("networkidle")</code> — SPA 不适用
              </li>
            </ul>
          </div>
        </div>
      </div>

      {/* ─── 6. 边界情况处理 ─── */}
      <div
        style={{
          background: '#fff7e6',
          border: '1px solid #ffd591',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#fa8c16',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-exclamation-circle" style={{ marginRight: 6 }} />
          6. 边界情况处理（P1 Lead Architect 提出）
        </div>
        <table
          style={{
            width: '100%',
            borderCollapse: 'collapse',
            fontSize: 12,
          }}
        >
          <thead>
            <tr style={{ background: '#fffbe6' }}>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #ffe58f',
                  textAlign: 'left',
                }}
              >
                边界
              </th>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #ffe58f',
                  textAlign: 'left',
                }}
              >
                风险
              </th>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #ffe58f',
                  textAlign: 'left',
                }}
              >
                缓解
              </th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                Vue nextTick
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                <code>count()=0</code> 但元素 100ms 后才出现
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                Step 4: <code>sleep(0.1)</code> + retry P1/P3/P5
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                CSS 动画中
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                <code>count()&gt;0</code> 但 visible=false (opacity transition)
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                do 阶段 <code>click(timeout=)</code> auto-wait 处理
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                position:fixed 容器
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                is_visible 误判 false（旧 bug）
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                <code>count()</code> 不受影响，反而修复此 bug
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                iframe 内元素
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                <code>count()</code> 跨 frame 不可靠？
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                保留 <code>_search_all_frames</code> helper 遍历
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                loading skeleton
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                <code>count()&gt;0</code> 但元素是 skeleton 占位
              </td>
              <td style={{ padding: 6, border: '1px solid #ffe58f' }}>
                Step 2 skeleton gate (必要 wait)
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      {/* ─── 7. P1 实施结果 ─── */}
      <div
        style={{
          background: '#f6ffed',
          border: '1px solid #b7eb8f',
          borderRadius: 6,
          padding: 16,
          margin: '12px 0',
        }}
      >
        <div
          style={{
            color: '#52c41a',
            fontWeight: 700,
            marginBottom: 8,
            fontSize: 13,
          }}
        >
          <i className="fas fa-check-circle" style={{ marginRight: 6 }} />
          7. P1+P2 实施结果（已落地）
        </div>
        <table
          style={{
            width: '100%',
            borderCollapse: 'collapse',
            fontSize: 12,
          }}
        >
          <thead>
            <tr style={{ background: '#fcffe6' }}>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'left',
                }}
              >
                Template
              </th>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                _locate_* 函数数
              </th>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                is_visible → count 转换
              </th>
              <th
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                剩余（do-phase 保留）
              </th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td style={{ padding: 6, border: '1px solid #d9f7be' }}>
                page_template.py.tpl
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                6
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#52c41a',
                  fontWeight: 600,
                }}
              >
                31
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#8c8c8c',
                }}
              >
                47
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #d9f7be' }}>
                form_template.py.tpl
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                6
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#52c41a',
                  fontWeight: 600,
                }}
              >
                49
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#8c8c8c',
                }}
              >
                68
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #d9f7be' }}>
                table_template.py.tpl
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                5
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#52c41a',
                  fontWeight: 600,
                }}
              >
                9
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#8c8c8c',
                }}
              >
                24
              </td>
            </tr>
            <tr>
              <td style={{ padding: 6, border: '1px solid #d9f7be' }}>
                modal_template.py.tpl
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                }}
              >
                2
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#52c41a',
                  fontWeight: 600,
                }}
              >
                2
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #d9f7be',
                  textAlign: 'right',
                  color: '#8c8c8c',
                }}
              >
                9
              </td>
            </tr>
            <tr style={{ background: '#f6ffed', fontWeight: 700 }}>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #b7eb8f',
                }}
              >
                合计
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #b7eb8f',
                  textAlign: 'right',
                }}
              >
                20
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #b7eb8f',
                  textAlign: 'right',
                  color: '#52c41a',
                }}
              >
                91
              </td>
              <td
                style={{
                  padding: 6,
                  border: '1px solid #b7eb8f',
                  textAlign: 'right',
                  color: '#8c8c8c',
                }}
              >
                148
              </td>
            </tr>
          </tbody>
        </table>
        <p
          style={{
            color: '#595959',
            fontSize: 12,
            margin: '8px 0 0 0',
          }}
        >
          <i className="fas fa-info-circle" style={{ marginRight: 4 }} />
          剩余 148 处 <code>is_visible(timeout=)</code> 都在非 <code>_locate_*</code>{' '}
          函数里（<code>_wait_for_content_ready</code>、
          <code>_click_with_spa_wait</code> 等 do-phase 函数），是合理的 auto-wait，
          不应该改。
        </p>
      </div>
    </div>

    {/* ─── Expert Quotes ─── */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-users" style={{ color: '#722ed1' }} />
        Expert Panel Verdict (17/20 support)
      </div>

      <Collapsible title="P3 Auto-waiting Specialist (most authoritative)" defaultOpen>
        <blockquote
          style={{
            borderLeft: '3px solid #722ed1',
            margin: 0,
            paddingLeft: 16,
            color: '#595959',
            lineHeight: 1.7,
          }}
        >
          <p>
            <strong>find 阶段用 <code>is_visible(timeout=N)</code> 是反模式。</strong>
          </p>
          <p>
            Playwright 的 <code>is_visible(timeout=)</code> 内部实现是{' '}
            <code>wait_for(state="visible", timeout=)</code>，<strong>
              本质是 actionability wait
            </strong>
            。它的设计目的是"等元素可交互"，不是"探测元素是否存在"。
          </p>
          <p>
            用于探测存在性时，应该用 <code>count()</code> —— 它是{' '}
            <strong>即时求值</strong>（snapshot，不等待）。
          </p>
        </blockquote>
      </Collapsible>

      <Collapsible title="P4 Locator Strategy Expert">
        <blockquote
          style={{
            borderLeft: '3px solid #722ed1',
            margin: 0,
            paddingLeft: 16,
            color: '#595959',
            lineHeight: 1.7,
          }}
        >
          <p>
            Locator 是惰性的，<code>is_visible(timeout=)</code> 强制求值破坏了这层抽象。
          </p>
          <p>
            <code>page.get_by_role("button", name="X")</code> 创建一个{' '}
            <strong>lazy locator</strong>，本身不查 DOM。调用{' '}
            <code>.count()</code> 是<strong>同步快照</strong>，调用{' '}
            <code>.is_visible(timeout=)</code> 是<strong>等待直到 visible 或超时</strong>。
          </p>
          <p>
            find 阶段用 <code>count()</code> 才符合 Locator 设计意图。
          </p>
        </blockquote>
      </Collapsible>

      <Collapsible title="G1 Selenium Veteran (10-year lesson)">
        <blockquote
          style={{
            borderLeft: '3px solid #722ed1',
            margin: 0,
            paddingLeft: 16,
            color: '#595959',
            lineHeight: 1.7,
          }}
        >
          <p>
            这是 Selenium 社区 10 年前踩过的坑。Selenium 有 implicit_wait（隐式等待）和
            explicit_wait（显式等待）。隐式等待作用于 findElement，会导致{' '}
            <strong>找不到元素时全局等待</strong>，多元素链路累计灾难。Selenium 4
            已经在淡化 implicit_wait。
          </p>
          <p>
            用户的 "find 用 0，do 用合理值" 本质就是 "显式等待只在动作点用"，方向正确。
          </p>
        </blockquote>
      </Collapsible>

      <Collapsible title="G3 Framework Architect (industry pattern)">
        <blockquote
          style={{
            borderLeft: '3px solid #722ed1',
            margin: 0,
            paddingLeft: 16,
            color: '#595959',
            lineHeight: 1.7,
          }}
        >
          <p>find/do 分层是行业成熟模式：</p>
          <ul>
            <li>Selenium: <code>find_element</code> (no wait) → <code>element.click()</code> (explicit wait)</li>
            <li>Cypress: <code>cy.get()</code> (retry) → <code>.click()</code> (action)</li>
            <li>Playwright 原生: <code>locator</code> (lazy) → <code>locator.click()</code> (auto-wait)</li>
          </ul>
          <p>
            当前 template 把 find 和 do 混在一个函数里，违反了所有这些框架的分层原则。
          </p>
        </blockquote>
      </Collapsible>

      <Collapsible title="P1 Lead Architect (3 edge cases to handle)">
        <blockquote
          style={{
            borderLeft: '3px solid #722ed1',
            margin: 0,
            paddingLeft: 16,
            color: '#595959',
            lineHeight: 1.7,
          }}
        >
          <p>方案可行，但要注意 3 个边界情况：</p>
          <ol>
            <li>
              <strong>元素异步渲染</strong>：<code>count()=0</code> 但元素 100ms
              后才出现 → find 误判不存在。<strong>缓解</strong>：find 前先做一次轻量级{' '}
              <code>wait_for_load_state("domcontentloaded")</code>。
            </li>
            <li>
              <strong>动画中元素</strong>：<code>count()&gt;0</code> 但{' '}
              <code>visible=false</code>（CSS opacity transition）→ find 通过但 do
              阶段 click 失败。<strong>缓解</strong>：do 阶段保留{' '}
              <code>click(timeout=)</code> auto-wait。
            </li>
            <li>
              <strong>iframe 内元素</strong>：<code>count()</code> 跨 frame
              不可靠。<strong>缓解</strong>：find 函数已有的 frame 遍历逻辑保留。
            </li>
          </ol>
        </blockquote>
      </Collapsible>
    </div>

    {/* ─── Migration Phases ─── */}
    <div className={styles.card}>
      <div className={styles.cardTitle}>
        <i className="fas fa-tasks" style={{ color: '#fa8c16' }} />
        Migration Phases (OpenSpec)
      </div>
      <table
        style={{
          width: '100%',
          borderCollapse: 'collapse',
          margin: '12px 0',
          fontSize: 13,
        }}
      >
        <thead>
          <tr style={{ background: '#fafafa' }}>
            <th
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'left',
              }}
            >
              Phase
            </th>
            <th
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'left',
              }}
            >
              Goal
            </th>
            <th
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                textAlign: 'left',
              }}
            >
              Risk
            </th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                fontWeight: 700,
                color: '#1890ff',
              }}
            >
              P1
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              Pilot <code>oneforma::_locate_page_button</code>, measure wall-clock
            </td>
            <td
              style={{ padding: 8, border: '1px solid #e8e8e8', color: '#52c41a' }}
            >
              🟢 Simple
            </td>
          </tr>
          <tr>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                fontWeight: 700,
                color: '#fa8c16',
              }}
            >
              P2
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              All 6 find functions in oneforma
            </td>
            <td
              style={{ padding: 8, border: '1px solid #e8e8e8', color: '#faad14' }}
            >
              🟡 Medium
            </td>
          </tr>
          <tr>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                fontWeight: 700,
                color: '#fa8c16',
              }}
            >
              P3
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              Do-phase cleanup (retain auto-wait)
            </td>
            <td
              style={{ padding: 8, border: '1px solid #e8e8e8', color: '#52c41a' }}
            >
              🟢 Simple
            </td>
          </tr>
          <tr>
            <td
              style={{
                padding: 8,
                border: '1px solid #e8e8e8',
                fontWeight: 700,
                color: '#f5222d',
              }}
            >
              P4
            </td>
            <td style={{ padding: 8, border: '1px solid #e8e8e8' }}>
              flow / ups / centrifuge / intune rollout
            </td>
            <td
              style={{ padding: 8, border: '1px solid #e8e8e8', color: '#faad14' }}
            >
              🟡 Medium
            </td>
          </tr>
        </tbody>
      </table>
      <p style={{ color: '#6b7280', fontSize: 13 }}>
        <i className="fas fa-info-circle" style={{ marginRight: 6 }} />
        Full spec:{' '}
        <code>docs/spec/MCPPlaywright-FindDoPhaseSplit-Spec.md</code>
      </p>
    </div>
  </div>
);
