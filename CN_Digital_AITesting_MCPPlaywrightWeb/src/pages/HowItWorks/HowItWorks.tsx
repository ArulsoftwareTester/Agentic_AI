import { useState } from 'react';
import styles from './index.module.less';

/* ═══════════════════════════════════════════════════════════════════════════
 *  HowItWorks.tsx — Recording Human-in-the-Loop
 *  From Debug Hell to Vocabulary Anchoring
 *
 *  Based on spec: .trae/specs/recording-human-in-the-loop/spec.md
 *  Design follows McpGuide.tsx patterns (custom CSS, no Ant Design)
 * ═══════════════════════════════════════════════════════════════════════════ */

// ─── Collapsible Component (same pattern as McpGuide) ───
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
type TabKey = 'pain' | 'value' | 'workflow' | 'closed-loop' | 'selector-gate' | 'limits' | 'cross-platform' | 'selector-first' | 'two-walls' | 'v6v7-evolution' | 'llm-fallback';

// ═══════════════════════════════════════════════════════════════════════════
// DIAGRAM CONSTANTS (English)
// ═══════════════════════════════════════════════════════════════════════════

// Tab 1: Debug Hell Loop
const DEBUG_HELL_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│                  DEBUG HELL LOOP (happens N times/day)              │
│                                                                     │
│   probe all pages  ──►  run case  ──►  Step 3 FAILS                │
│      ▲                                │                            │
│      │                                ▼                            │
│      │                         selector is wrong                   │
│      │                                │                            │
│      │                                ▼                            │
│      │                         fix yaml file                       │
│      │                                │                            │
│      │                                ▼                            │
│      │                         re-run case                        │
│      │                                │                            │
│      │                                ▼                            │
│      │                         Step 5 FAILS                       │
│      │                                │                            │
│      │                                ▼                            │
│      │                         no builder found                   │
│      │                                │                            │
│      │                                ▼                            │
│      │                         write template snippet             │
│      │                                │                            │
│      │                                ▼                            │
│      │                         re-run case                        │
│      │                                │                            │
│      │                                ▼                            │
│      │                         Step 7 FAILS                       │
│      │                                │                            │
│      └───────────  repeat N times  ◄─┘                            │
│                                                                     │
│  Problem: every failure is one-shot, system never learns           │
│  Symptom: N problems = N debug sessions = N hours                   │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 1: Vocabulary Barrier
const VOCABULARY_BARRIER_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│               VOCABULARY BARRIER WHEN WRITING NL                    │
│                                                                     │
│  User writing NL step for a dropdown:                              │
│                                                                     │
│    "Should I write 'choice' or 'select' or 'click'?"               │
│    "Should I call it 'option' or 'item' or 'value'?"              │
│    "Is this 'Username' or 'username' or 'Account'?"               │
│                                                                     │
│         ╔═══════════════════════════════════════════╗               │
│         ║  RESULT: writer freezes, asks around,      ║               │
│         ║  guesses wrong, rewrites, debugs again     ║               │
│         ╚═══════════════════════════════════════════╝               │
│                                                                     │
│  This is NOT a "tooling" problem — it's a "vocabulary" problem.    │
│  Recording fixes the verb (select/click/fill) so the writer       │
│  only needs to fix the noun (business name).                       │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 2: Vocabulary Anchoring
const VOCABULARY_ANCHORING_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│             RECORDING = VOCABULARY ANCHORING                        │
│                                                                     │
│  Before recording (writer's dilemma):                              │
│    "choice" vs "select" vs "click"  ←  action verb unknown         │
│    "option" vs "item" vs "value"    ←  target noun unknown         │
│                                                                     │
│  After recording (verbs are locked):                               │
│    action="select"  ←  LOCKED by recorder (via _infer_action)      │
│    target.text="English"  ←  LOCKED by recorder (actual clicked)   │
│                                                                     │
│  User only edits the NOUN:                                         │
│    "Select 'English' from 'Language' dropdown"                     │
│                     ↓ user edits ↓                                 │
│    "Select 'English' from 'Target Language' dropdown"             │
│     (verb stays "Select", only business name changes)             │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 2: Behavior Demo
const BEHAVIOR_DEMO_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│           RECORDING = BEHAVIOR DEMONSTRATION                       │
│                                                                     │
│  User clicks <button class="ant-btn-primary">Submit</button>       │
│         │                                                          │
│         ▼                                                          │
│  JS listener captures 20+ DOM features:                           │
│    tag=button, role=button, text="Submit",                        │
│    class="ant-btn-primary", selector="button.ant-btn-primary"     │
│         │                                                          │
│         ▼                                                          │
│  _infer_target_type: button → "button"                            │
│  _infer_action_from_target: button → "click"                       │
│         │                                                          │
│         ▼                                                          │
│  NL draft: "Click the 'Submit' button"                            │
│  (action verb is standard, target text is anchored)              │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 2: Screenshot Evidence
const SCREENSHOT_EVIDENCE_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│           RECORDING = SCREENSHOT EVIDENCE                           │
│                                                                     │
│  Step 3: Click the 'Submit' button   [📷 thumbnail]                │
│           ↑ user sees screenshot of the actual button              │
│                                                                     │
│  Element-level screenshot (clip=bbox):                              │
│    - Shows exactly which element was clicked                       │
│    - User confirms "yes, that's the Submit button"                │
│    - Or edits: "Click the 'Submit Translation Request' button"    │
│                                                                     │
│  Fallback: full-page screenshot                                    │
│    - When element-level fails (selector stale)                    │
│    - Shows page context (popups, overlays, layout)               │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 3: Human-in-the-Loop Workflow
const HITL_WORKFLOW_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│              HUMAN-IN-THE-LOOP WORKFLOW                             │
│                                                                     │
│  ┌─────────────────────────────────────────────┐                    │
│  │  1. RECORD (coach guides + screenshots)     │                   │
│  │     user operates browser                   │                    │
│  │     each step: DOM features + screenshot    │                   │
│  │     NL draft: "Select 'English' from '...' dropdown"            │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  2. SCREENSHOT (visual evidence per step)    │                   │
│  │     element-level screenshot (clip=bbox)     │                   │
│  │     fallback: full-page screenshot          │                    │
│  │     bound to step_no (1-based)              │                    │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  3. HUMAN EDITS INTENT NOUNS (edit view)    │                   │
│  │     StepEditor shows: [📷] NL draft         │                    │
│  │     user sees screenshot → confirms         │                    │
│  │     edits: 'Language' → 'Target Language'   │                   │
│  │     (action verb STAYS, only noun changes)  │                   │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  4. RE-RUN (Run From Start / Run Standard)  │                   │
│  │     LLM receives human-reviewed NL          │                    │
│  │     → intent_hint with business semantics   │                   │
│  │     → execution passes                      │                    │
│  └─────────────────────────────────────────────┘                    │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 4: Closed Loop with C1-Fix
const C1_FIX_CLOSED_LOOP_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│         CLOSED LOOP WITH C1-FIX (verified_run sedimentation)        │
│                                                                     │
│  ┌─────────────────────────────────────────────┐                    │
│  │  RECORDING (vocabulary anchoring + screenshots)                │
│  │  sediment: write_learned → CapabilityLearned                   │
│  │            (source=recording, has selector, confidence=0.7)    │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  HUMAN REVIEW (edit view, screenshot-guided)                   │
│  │  user edits intent nouns, action verbs stay                    │
│  │  TestStepComplete.action = "Click the 'Submit' button"         │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  RE-RUN (Run From Start / Run Standard)     │                   │
│  │  fast-path query:                                              │
│  │    ├─ HIT source=recording → use recorded hint (has selector)  │
│  │    └─ MISS → LLM → produces intent_hint (with business sem.)  │
│  │  execute → page.evaluate → PASSED                             │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  ★ C1-FIX: SEDIMENT VERIFIED INTENT_HINT   │                   │
│  │  if (passed && _currentStepLearnedId == 0):                   │
│  │    UpsertAsync(CapabilityLearned{                              │
│  │      source = "verified_run",                                  │
│  │      IntentHintJson = LLM-produced hint,                      │
│  │      Confidence = 0.7                                          │
│  │    })                                                           │
│  └────────────────────┬────────────────────────┘                    │
│                       ▼                                            │
│  ┌─────────────────────────────────────────────┐                    │
│  │  NEXT SIMILAR SCENARIO (fast-path HIT)      │                   │
│  │  fast-path query:                                              │
│  │    ├─ HIT source=verified_run → 1.5s, action+noun both right  │
│  │    ├─ HIT source=recording → 1.5s, recorded hint              │
│  │    └─ MISS → LLM → 9s (fallback)                              │
│  │  ★ No need to re-record (verified_run already sediment)      │
│  └─────────────────────────────────────────────┘                    │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 4: C1 Breakpoint (before fix)
const C1_BREAKPOINT_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│           C1 BREAKPOINT (before fix — code trace result)            │
│                                                                     │
│  Step 1: record NL + screenshot     ✅ works                        │
│  Step 2: human edits intent         ✅ works                        │
│  Step 3: re-run → LLM produces hint ✅ works                        │
│  Step 4: execute → passed           ✅ works                        │
│  Step 5: sediment to CapabilityLearned  ❌ BROKEN                  │
│                                                                     │
│  Root cause (OrchestratorStepExecutor L894-911):                   │
│    if (result.Status == "passed" && _currentStepLearnedId > 0)      │
│    {                                                                │
│        await _capabilityLearnedBll.StrengthenAsync(...);            │
│    }                                                                │
│                                                                     │
│  _currentStepLearnedId > 0 ONLY on fast-path HIT.                  │
│  fast-path MISS → LLM → success → _currentStepLearnedId == 0       │
│  → does NOT enter StrengthenAsync                                  │
│  → does NOT create new CapabilityLearned record                    │
│                                                                     │
│  Result: human-reviewed + LLM-produced + execution-verified        │
│  intent_hint is DISCARDED. Every re-run hits LLM again (9s/step).  │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 5: Selector Quality Gate
const SELECTOR_QUALITY_GATE_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│              SELECTOR QUALITY GATE (6 unstable patterns)            │
│                                                                     │
│  Recording captures selectors → quality gate filters →             │
│  only stable selectors sediment to recording.gen.yaml              │
│                                                                     │
│  ┌──────────────────────────────────────────────────────┐           │
│  │  PATTERN 1: Dynamic ID                               │           │
│  │  #react-uid-1234abc  →  REJECTED (changes per render)│           │
│  ├──────────────────────────────────────────────────────┤           │
│  │  PATTERN 2: Hashed class                             │           │
│  │  .css-1a2b3c  →  REJECTED (build-hash, not stable)  │           │
│  ├──────────────────────────────────────────────────────┤           │
│  │  PATTERN 3: Container selector                       │           │
│  │  div > div > button  →  REJECTED (too brittle)       │           │
│  ├──────────────────────────────────────────────────────┤           │
│  │  PATTERN 4: Bare tag                                 │           │
│  │  button  →  REJECTED (matches everything)           │           │
│  ├──────────────────────────────────────────────────────┤           │
│  │  PATTERN 5: Transient class                          │           │
│  │  .is-loading .active  →  REJECTED (state-based)     │           │
│  ├──────────────────────────────────────────────────────┤           │
│  │  PATTERN 6: Dynamic text                             │           │
│  │  :has-text("2024-Q1")  →  REJECTED (data changes)   │           │
│  └──────────────────────────────────────────────────────┘           │
│                                                                     │
│  ACCEPTED: semantic selectors (aria-label, role, stable class)     │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 7: Cross-Platform
const CROSS_PLATFORM_DIAGRAM = `┌─────────────────────────────────────────────────────────────────┐
│              SEMANTIC LAYER (Platform-Agnostic)                  │
│                                                                  │
│   Intent: fill + "Username" + context: form                     │
│   Locator: { label: "Username", container: ".el-form" }         │
│                                                                  │
│   ┌──────────────────────────────────────────────────────┐      │
│   │           IExecutor (Adapter Interface)               │      │
│   │   click(locator)  fill(locator, value)  get_text()   │      │
│   └────┬──────────┬──────────┬──────────┬────────────────┘      │
│        │          │          │          │                        │
│        ▼          ▼          ▼          ▼                        │
│   ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────────┐           │
│   │Playwright│ │Appium   │ │WinApp   │ │Future       │           │
│   │Adapter   │ │Adapter  │ │Driver   │ │Adapters     │           │
│   │(Web DOM) │ │(iOS/    │ │(Win     │ │(??? )       │           │
│   │          │ │Android) │ │ desktop)│ │             │           │
│   └─────────┘ └─────────┘ └─────────┘ └─────────────┘           │
│                                                                  │
│   KEY: You test "user behavior", not "browser DOM"              │
└─────────────────────────────────────────────────────────────────┘`;

// ═══════════════════════════════════════════════════════════════════════════
// TAB 8: RECORDER SELECTOR-FIRST LOCATION
// ═══════════════════════════════════════════════════════════════════════════

// Tab 8 / Section 1: 6 Architecture Breakpoints
const SIX_BREAKPOINTS_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│              6 ARCHITECTURE BREAKPOINTS (before the fix)            │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  BREAKPOINT 1: Selector Captured But Never Used            │    │
│  │  Recorder builds selector (buildSelector) → IntentHint      │    │
│  │  Template parses _semantic, ignores target.selector         │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  BREAKPOINT 2: Strategy Explosion (7 _locate_xxx funcs)    │    │
│  │  Each new UI pattern → new _locate_xxx function             │    │
│  │  Manual wiring through 4 places (template / registry /     │    │
│  │  click branch / AST whitelist)                              │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  BREAKPOINT 3: EAD Table Empty                              │    │
│  │  Recorded locator never sedimented to ElementAliasDict      │    │
│  │  Handwritten NL steps cannot look up recorded elements      │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  BREAKPOINT 4: Manual _ALL_HELPERS Footgun                 │    │
│  │  New helper added to template but not to _ALL_HELPERS list │    │
│  │  → silently trimmed during rendering → execution fails      │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  BREAKPOINT 5: LLM 30s × 4 = 120s Cascading Waits          │    │
│  │  LLM retry scripts nest 4× wait_for(state=visible, t=30s)  │    │
│  │  Total wait = 120s → step timeout exhausted on 1 element     │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │  BREAKPOINT 6: Playwright Doesn't Recognize Non-Std UI     │    │
│  │  Icon-only buttons (lucide-pencil SVG, no text/aria)        │    │
│  │  Clickable cards (div with onClick, no button role)         │    │
│  │  Tooltip-only buttons (Radix tooltip, no native title)      │    │
│  └─────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 8 / Section 2: Root Cause — captured but never used
const SELECTOR_GAP_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│        ROOT CAUSE: EXECUTION RE-DERIVES DOM FROM NL TEXT            │
│                                                                     │
│  RECORDER (at click time):                                          │
│    user clicks <button class="inline-flex items-center">            │
│         │                                                           │
│         ▼                                                           │
│    JS listener captures selector="button.inline-flex.items-center"  │
│         │                                                           │
│         ▼                                                           │
│    features.selector → nl_converter → target.selector               │
│         │                                                           │
│         ▼                                                           │
│    IntentHint JSON: { target: { selector: "button..." } }           │
│                                                                     │
│  EXECUTION (at run time):                                           │
│    IntentHint JSON arrives → template parses _semantic              │
│         │                                                           │
│         ▼                                                           │
│    template IGNORES target.selector  ← THE GAP                     │
│         │                                                           │
│         ▼                                                           │
│    template tries _locate_shadcn_button(label_text)                 │
│         │                                                           │
│         ▼                                                           │
│    label_text = "" (icon-only button has no text)                  │
│         │                                                           │
│         ▼                                                           │
│    ❌ FAIL: "Button not found"                                      │
│                                                                     │
│  THE GAP: recorder KNEW the selector;                              │
│           execution RE-DERIVED location from NL text.               │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 8 / Section 3: recorded_locator data structure
const RECORDED_LOCATOR_STRUCTURE = `┌─────────────────────────────────────────────────────────────────────┐
│              THE recorded_locator DATA STRUCTURE                    │
│                                                                     │
│  recorded_locator = {                                               │
│    css_selector:    "button.inline-flex.items-center",             │
│    ordinal_index:   2,  // 3rd button among same-tag siblings      │
│    depth_path:      "main>div:nth-child(3)>button:nth-child(2)",   │
│    composite_key:   "button|inline-flex.items-center|2|QA Mul",    │
│    container_anchor: {                                              │
│      heading:       "QA Multiplier",                               │
│      card_selector: "div.rounded-lg.border:has(h3:has-text(\\"QA\\"))"│
│    }                                                                │
│  }                                                                  │
│                                                                     │
│  ┌─ WHEN TO USE EACH FIELD ────────────────────────────────────┐   │
│  │  css_selector    → when it has #id, [data-testid, [aria-    │   │
│  │                     label, or :has-text(...)                │   │
│  │  ordinal_index   → when css_selector matches multiple btns  │   │
│  │  depth_path      → when css_selector is fragile to re-rndr │   │
│  │  composite_key   → for EAD deduplication + lookup          │   │
│  │  container_anchor→ for icon-only buttons in a named card    │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  ICON-ONLY BUTTON (no text/aria):                                   │
│    css_selector alone → matches 5+ buttons (NOT specific)          │
│    css_selector + ordinal_index + container_anchor → UNIQUE ✅      │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 8 / Section 4: 4-Strategy Location Chain
const LOCATOR_STRATEGY_CHAIN = `┌─────────────────────────────────────────────────────────────────────┐
│      _locate_by_recorded_locator — 4-STRATEGY CHAIN                │
│                                                                     │
│  recorded_locator arrives in IntentHint                             │
│         │                                                           │
│         ▼                                                           │
│  ┌─ STRATEGY 1: css_selector ─────────────────────────────────┐    │
│  │  if css_selector contains #id / [data-testid / [aria-label│    │
│  │     / :has-text(...)                                       │    │
│  │  → page.locator(css_selector) → count() > 0 → RETURN ✅    │    │
│  └────────────────────────────────────────────────────────────┘    │
│         │ (miss)                                                    │
│         ▼                                                           │
│  ┌─ STRATEGY 2: container_anchor + ordinal ───────────────────┐   │
│  │  card_selector + ordinal_index among matching children     │    │
│  │  → page.locator(card_selector)                             │    │
│  │       .locator("button").nth(ordinal_index)                │    │
│  │  → RETURN ✅ (works for icon-only buttons in named card)    │    │
│  └────────────────────────────────────────────────────────────┘    │
│         │ (miss)                                                    │
│         ▼                                                           │
│  ┌─ STRATEGY 3: depth_path ──────────────────────────────────┐    │
│  │  page.locator("main>div:nth-child(3)>button:nth-child(2)")│    │
│  │  → RETURN ✅ (resilient to class changes; fragile to DOM)  │    │
│  └────────────────────────────────────────────────────────────┘    │
│         │ (miss)                                                    │
│         ▼                                                           │
│  ┌─ STRATEGY 4: css_selector + ordinal_index ────────────────┐    │
│  │  page.locator(css_selector).nth(ordinal_index)            │    │
│  │  → RETURN ✅ (last resort; picks Nth match)                │    │
│  └────────────────────────────────────────────────────────────┘    │
│         │ (all miss)                                                │
│         ▼                                                           │
│  return None → fall through to existing _locate_xxx strategies     │
│  (_locate_shadcn_button → _locate_icon_button → _locate_card)     │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 8 / Section 5: End-to-End Data Flow
const SELECTOR_FIRST_FLOW_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│       END-TO-END DATA FLOW: RECORDING → EXECUTION                   │
│                                                                     │
│  ┌─ 1. RECORD (recording_manager.py JS) ──────────────────────┐   │
│  │  user clicks <button>                                       │  │
│  │  JS getOrdinalIndex() + getDepthPath() + buildCompositeKey()│  │
│  │  → features.recorded_locator (5 fields)                     │  │
│  └────────────────────────┬────────────────────────────────────┘   │
│                           ▼                                        │
│  ┌─ 2. NL CONVERTER (nl_converter.py) ───────────────────────┐   │
│  │  _attach_recorded_locator(features) → IntentHint           │  │
│  │  target.semantic_locator.recorded_locator = { ... }         │  │
│  │  survives LLM refinement (_restore_recorded_locator)        │  │
│  └────────────────────────┬────────────────────────────────────┘   │
│                           ▼                                        │
│  ┌─ 3. C# BACKEND (OrchestratorModels.cs) ───────────────────┐   │
│  │  IntentHintParser.Parse → SemanticLocator.RecordedLocator  │  │
│  │  PreserveRecorderFieldsThroughStandardization keeps it      │  │
│  │  through Run Standard regeneration                           │  │
│  └────────────────────────┬────────────────────────────────────┘   │
│                           ▼                                        │
│  ┌─ 4. TEMPLATE (page_template.py.tpl) ──────────────────────┐   │
│  │  _recorded_locator = _semantic.get("recorded_locator")      │  │
│  │  click branch → _locate_by_recorded_locator(locator) FIRST │  │
│  │  → 4-strategy chain → RETURN locator or None                │  │
│  └────────────────────────┬────────────────────────────────────┘   │
│                           ▼                                        │
│  ┌─ 5. EXECUTE → on PASS, EAD SEDIMENT ─────────────────────┐    │
│  │  UpsertAsync(composite_key, recorded_locator) → EAD table   │   │
│  │  next handwritten NL step can look up by composite_key      │   │
│  └─────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 8 / Section 6: Automatic Helper Discovery
const AUTO_DISCOVERY_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│   AUTOMATIC HELPER DISCOVERY (kills the _ALL_HELPERS footgun)       │
│                                                                     │
│  BEFORE (manual list — footgun):                                    │
│    _ALL_HELPERS = [                                                 │
│      '_locate_shadcn_button',                                       │
│      '_locate_icon_button',                                          │
│      '_locate_clickable_card',                                       │
│      # ← engineer adds _locate_by_recorded_locator to template      │
│      # ← but forgets to add it here                                  │
│      # → SILENTLY TRIMMED during rendering                          │
│      # → execution fails with "function not defined"                │
│    ]                                                                │
│                                                                     │
│  AFTER (auto-discovery via AST scan):                               │
│    _HELPER_DEF_RE = re.compile(r'^async def (_\\w+)\\(')            │
│    _ALL_HELPERS = ExecutorBase.discover_helpers(template_text)      │
│    # scans template → finds all "async def _xxx(" → auto-registers  │
│    # engineer adds function → automatically included (no manual)     │
│    # _ACTION_HELPER_NAMES still controls per-action mapping          │
│                                                                     │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  ELIMINATED FAILURE MODE:                                   │   │
│  │  "function trimmed by template" — silent failure when      │   │
│  │  helper exists in template but omitted from _ALL_HELPERS   │   │
│  └──────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────┘`;

// Tab 8 / Section 7: LLM Script Timeout Cap
const TIMEOUT_CAP_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│          LLM SCRIPT TIMEOUT CAP (eliminating 120s cascades)         │
│                                                                     │
│  BEFORE (cascading 30s waits):                                      │
│    LLM retry script generates:                                      │
│      await btn.wait_for(state="visible", timeout=30000)   # 30s     │
│      await form.wait_for(state="visible", timeout=30000)  # 30s     │
│      await dialog.wait_for(state="visible", timeout=30000) # 30s     │
│      await save.wait_for(state="visible", timeout=30000)  # 30s     │
│                                                                     │
│    Total wait = 4 × 30s = 120s                                      │
│    Step timeout (2min) = 120s                                      │
│    → ENTIRE step budget consumed on missing elements                │
│    → no time left for actual action                                 │
│                                                                     │
│  AFTER (5s AST cap):                                                │
│    _validate_generated_script scans AST Call nodes                  │
│    if any timeout > 5000: raise ValueError                          │
│    → LLM re-prompted with corrected constraint                       │
│                                                                     │
│    Result: 4 × 5s = 20s max for waits                               │
│    → 100s left for actual execution                                 │
│    → step timeout no longer consumed by missing elements             │
└─────────────────────────────────────────────────────────────────────┘`;

// ═══════════════════════════════════════════════════════════════════════════
// MAIN COMPONENT
// ═══════════════════════════════════════════════════════════════════════════

const HowItWorks = () => {
  const [activeTab, setActiveTab] = useState<TabKey>('pain');

  return (
    <div className={styles.guidePage}>
      {/* ─── Top Navigation ─── */}
      <div className={styles.topNav}>
        <div className={styles.topNavInner}>
          <div className={styles.topNavBrand}>
            <i className="fas fa-video" />
            Recording Human-in-the-Loop
          </div>
          <div className={styles.topNavTabs}>
            <button
              className={`${styles.topNavTab} ${activeTab === 'pain' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('pain')}
            >
              <i className="fas fa-bug" style={{ marginRight: 6 }} />The Real Pain
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'value' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('value')}
            >
              <i className="fas fa-lightbulb" style={{ marginRight: 6 }} />True Value
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'workflow' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('workflow')}
            >
              <i className="fas fa-project-diagram" style={{ marginRight: 6 }} />HitL Workflow
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'closed-loop' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('closed-loop')}
            >
              <i className="fas fa-sync" style={{ marginRight: 6 }} />Closed Loop + C1-Fix
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'selector-gate' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('selector-gate')}
            >
              <i className="fas fa-shield-alt" style={{ marginRight: 6 }} />Selector Gate
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'limits' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('limits')}
            >
              <i className="fas fa-balance-scale" style={{ marginRight: 6 }} />Can / Cannot
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'cross-platform' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('cross-platform')}
            >
              <i className="fas fa-globe" style={{ marginRight: 6 }} />Cross-Platform
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'selector-first' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('selector-first')}
            >
              <i className="fas fa-crosshairs" style={{ marginRight: 6 }} />Selector-First
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'two-walls' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('two-walls')}
            >
              <i className="fas fa-grip-lines" style={{ marginRight: 6 }} />Two Walls
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'v6v7-evolution' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('v6v7-evolution')}
            >
              <i className="fas fa-layer-group" style={{ marginRight: 6 }} />V6/V7/V8 Evolution
            </button>
            <button
              className={`${styles.topNavTab} ${activeTab === 'llm-fallback' ? styles.topNavTabActive : ''}`}
              onClick={() => setActiveTab('llm-fallback')}
            >
              <i className="fas fa-robot" style={{ marginRight: 6 }} />LLM Fallback Rules
            </button>
          </div>
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 1: THE REAL PAIN
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'pain' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-bug" /> Tab 1 of 8
              </div>
              <h1>The Real Pain<br />Debug Hell &amp; Vocabulary Barrier</h1>
              <p className={styles.heroDesc}>
                Two intertwined pains make writing test cases painful: the <strong>debug hell loop</strong>{' '}
                (every failure is one-shot, system never learns) and the <strong>vocabulary barrier</strong>{' '}
                (writers freeze on "choice vs select vs click"). Recording addresses both.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-bug" /> Debug Hell</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-keyboard" /> Vocabulary Barrier</span>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-clock" /> N hours wasted</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: Debug Hell Loop */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-fire" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Debug Hell Loop</div>
                  <div className={styles.sectionSubtitle}>Every new project repeats this cycle N times</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  When onboarding a new project, every test case run hits a failure, requires a fix,
                  and re-runs — only to fail at a later step. The system learns <strong>one selector per failure</strong>,
                  and only <strong>after the case breaks</strong>. N problems = N debug sessions = N hours.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{DEBUG_HELL_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Root Cause: Passive Learning</div>
                  The system only records a gap <strong>after execution fails</strong>. During recording,
                  the user performs 10 actions, but the system does not know which 3 are gaps — because
                  no execution has happened yet. Every gap is discovered late, one at a time.
                </div>
              </div>
            </div>

            {/* Section 2: Vocabulary Barrier */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-keyboard" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The Vocabulary Barrier When Writing NL</div>
                  <div className={styles.sectionSubtitle}>Writers freeze on action verbs and target nouns</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  Writing natural-language steps is harder than it looks. The writer must guess the
                  correct action verb (<code>choice</code> vs <code>select</code> vs <code>click</code>),
                  the correct target noun (<code>option</code> vs <code>item</code> vs <code>value</code>),
                  and the correct field label (<code>Username</code> vs <code>username</code> vs <code>Account</code>).
                  Each wrong guess becomes a debug session.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffd591', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{VOCABULARY_BARRIER_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Key Insight: Vocabulary, Not Tooling</div>
                  This is NOT a "tooling" problem — it's a <strong>vocabulary problem</strong>. Recording
                  fixes the action verb (select/click/fill) so the writer only needs to fix the noun
                  (business name). This insight reshapes the entire recording value proposition.
                </div>
              </div>
            </div>

            {/* Section 3: Two Pains Combined */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-link" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>How the Two Pains Combine</div>
                  <div className={styles.sectionSubtitle}>Debug hell + vocabulary barrier = slow onboarding</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Pain</th>
                      <th>Symptom</th>
                      <th>Root Cause</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Debug Hell</strong></td>
                      <td>N hours debugging per new project</td>
                      <td>System learns only after execution fails</td>
                    </tr>
                    <tr>
                      <td><strong>Vocabulary Barrier</strong></td>
                      <td>Writer freezes, guesses wrong, rewrites</td>
                      <td>Action verb and target noun are unknown until runtime</td>
                    </tr>
                    <tr>
                      <td><strong>Combined</strong></td>
                      <td>Onboarding takes days, not minutes</td>
                      <td>Each wrong NL step becomes a debug session</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <Collapsible title="Technical Details: The 3 Passive Learning Components" defaultOpen={false}>
                <div className={styles.card}>
                  <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                    <li><code>AutoHealer</code>: learns when CSS selector icon-location fails</li>
                    <li><code>EAD</code>: learns when tag label does not match</li>
                    <li><code>CapabilityGap</code>: records a gap when LLM routing has no builder</li>
                  </ul>
                  <p style={{ fontSize: 13, color: '#6b7280', marginTop: 12 }}>
                    Common issue: failures are sporadic, learning opportunities are rare. The user
                    performs 10 actions during recording, but the system does not know which 3 are gaps
                    (because no execution has occurred).
                  </p>
                </div>
              </Collapsible>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 2: RECORDING'S TRUE VALUE
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'value' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-lightbulb" /> Tab 2 of 7
              </div>
              <h1>Recording's True Value<br />Vocabulary Anchoring + Behavior + Evidence</h1>
              <p className={styles.heroDesc}>
                Recording's first value is <strong>NOT "accelerator"</strong> — it's <strong>vocabulary anchoring</strong>.
                Users no longer struggle with "choice vs select vs click" because recording already
                fixed the action verb. Combined with behavior demonstration and screenshot evidence,
                recording becomes the foundation for high-quality NL.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-anchor" /> Vocabulary Anchoring</span>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-play" /> Behavior Demo</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-camera" /> Screenshot Evidence</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: Vocabulary Anchoring */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-anchor" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Vocabulary Anchoring</div>
                  <div className={styles.sectionSubtitle}>Action verbs are locked; users only edit nouns</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The recorder's <code>_infer_target_type</code> maps HTML tag/role to a standard type
                  (button/link/select/option/input/checkbox/radio/menu_item). Then{' '}
                  <code>_infer_action_from_target</code> maps the target type to a standard action
                  (select → "select", button → "click", input → "fill"). <strong>This mapping is already done
                  by the recorder</strong> — the draft NL already uses standard action vocabulary.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{VOCABULARY_ANCHORING_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-quote-left ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Core Insight (spec §11.1)</div>
                  "Recording's first value is NOT 'accelerator' — it's 'vocabulary anchoring'. Users
                  no longer struggle with 'choice vs select vs click' because recording already fixed
                  the action verb."
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Writer's Barrier</th>
                      <th>How Recording Solves It</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>Should I write "choice" or "select" or "click" for a dropdown?</td>
                      <td>Recording outputs <code>action="select"</code> — verb is locked</td>
                    </tr>
                    <tr>
                      <td>Should I call it "option" or "item" or "value"?</td>
                      <td>Recording outputs <code>target.text="English"</code> — text is anchored</td>
                    </tr>
                    <tr>
                      <td>Is this input "Username" or "username" or "Account"?</td>
                      <td>Recording reads aria-label/label/placeholder → <code>target.text="Username"</code></td>
                    </tr>
                    <tr>
                      <td>Which button in the popup should I click?</td>
                      <td>Recording records the one the user actually clicked — behavior anchored</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* Section 2: Behavior Demonstration */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-play" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Behavior Demonstration</div>
                  <div className={styles.sectionSubtitle}>Recording captures what the user actually did</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  When the user clicks a button, the JS listener captures 20+ DOM features (tag, role,
                  text, class, selector, aria-label, etc.). The recorder then infers the target type
                  and action, producing a draft NL with standard vocabulary. This is <strong>ground truth</strong> —
                  the user actually performed this action on this element.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#69c0ff', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{BEHAVIOR_DEMO_DIAGRAM}</pre>
              </div>

              <Collapsible title="Code Evidence: nl_converter.py L222-259" defaultOpen={false}>
                <div className={styles.card}>
                  <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                    <li><code>_infer_target_type</code>: maps HTML tag/role → standard type (button/link/select/option/input/checkbox/radio/menu_item)</li>
                    <li><code>_infer_action_from_target</code>: maps target_type → standard action (select → "select", button → "click", input → "fill")</li>
                    <li>The draft NL already uses standard action vocabulary — the user does not need to choose the verb</li>
                  </ul>
                </div>
              </Collapsible>
            </div>

            {/* Section 3: Screenshot Evidence */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-camera" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Screenshot Evidence</div>
                  <div className={styles.sectionSubtitle}>Visual proof so users can edit intent nouns with confidence</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  Without screenshots, the user sees <code>"Select 'English' from 'Language' dropdown"</code>{' '}
                  but does not know which dropdown, which value, or what the page looked like. With
                  screenshots, the user sees the dropdown and the selected "English" — and knows to change
                  'Language' to 'Target Language' (business name), keeping the value unchanged.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#d3adf7', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{SCREENSHOT_EVIDENCE_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Element-Level Screenshot (Recommended)</div>
                  <code>page.screenshot(clip=element_bbox)</code> captures the exact element the user
                  clicked. Fallback: full-page screenshot when the element-level capture fails (selector
                  stale, element already removed). Screenshots are bound to <code>step_no</code> (1-based).
                </div>
              </div>
            </div>

            {/* Section 4: Repositioned Value */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-sync-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Repositioned: Vocabulary + Behavior + Evidence</div>
                  <div className={styles.sectionSubtitle}>Recording is not an "accelerator" — it's a vocabulary anchorer</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Value Dimension</th>
                      <th>Old Positioning</th>
                      <th>New Positioning (spec §11.3)</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Core Problem Solved</strong></td>
                      <td>"LLM routing is slow"</td>
                      <td>"Action vocabulary barrier when writing NL" + "LLM routing is slow"</td>
                    </tr>
                    <tr>
                      <td><strong>Recording's True Identity</strong></td>
                      <td>Accelerator</td>
                      <td>Vocabulary anchorer (verbs locked) + behavior demonstrator + screenshot evidence</td>
                    </tr>
                    <tr>
                      <td><strong>Human Review Goal</strong></td>
                      <td>Edit intent</td>
                      <td>Edit <strong>intent nouns</strong> (business names, values, descriptions); action verbs stay</td>
                    </tr>
                    <tr>
                      <td><strong>C1-Fix Value</strong></td>
                      <td>Sediment intent_hint</td>
                      <td>Sediment <strong>standard action + human-reviewed noun</strong> intent_hint</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 3: HUMAN-IN-THE-LOOP WORKFLOW
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'workflow' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-project-diagram" /> Tab 3 of 8
              </div>
              <h1>Human-in-the-Loop Workflow<br />Record → Screenshot → Edit Nouns → Re-run</h1>
              <p className={styles.heroDesc}>
                The closed loop: record with screenshots → human reviews screenshots and edits intent
                nouns (action verbs stay) → re-run with human-reviewed NL → LLM produces intent_hint
                with business semantics → execution passes.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-video" /> Record</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-camera" /> Screenshot</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-edit" /> Edit Nouns</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-redo" /> Re-run</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: Full Workflow Diagram */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Full Human-in-the-Loop Workflow</div>
                  <div className={styles.sectionSubtitle}>4 stages: record → screenshot → edit → re-run</div>
                </div>
              </div>

              <div className={styles.card}>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{HITL_WORKFLOW_DIAGRAM}</pre>
              </div>
            </div>

            {/* Section 2: NL Draft Examples */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-file-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>NL Draft: What Recording Produces vs What Human Edits</div>
                  <div className={styles.sectionSubtitle}>Action verbs stay; only intent nouns change</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Element Type</th>
                      <th>Recording NL Draft</th>
                      <th>Human-Edited NL (only nouns change)</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Dropdown</strong></td>
                      <td><code>Select 'English' from 'Language' dropdown</code></td>
                      <td><code>Select 'English' from 'Target Language' dropdown</code></td>
                    </tr>
                    <tr>
                      <td><strong>Checkbox</strong></td>
                      <td><code>Check the 'Accept Terms' checkbox</code></td>
                      <td><code>Check the 'I agree to the terms' checkbox</code></td>
                    </tr>
                    <tr>
                      <td><strong>Input</strong></td>
                      <td><code>Fill 'admin@test.com' in the 'Email' input</code></td>
                      <td><code>Fill 'admin@test.com' in the 'Login Email' input</code></td>
                    </tr>
                    <tr>
                      <td><strong>Button</strong></td>
                      <td><code>Click the 'Submit' button</code></td>
                      <td><code>Click the 'Submit Translation Request' button</code></td>
                    </tr>
                    <tr>
                      <td><strong>Menu</strong></td>
                      <td><code>Navigate to 'Settings &gt; Users' menu</code></td>
                      <td><code>Navigate to 'Administration &gt; User Management' menu</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Action Verbs Stay, Only Nouns Change</div>
                  <code>Select</code>, <code>Check</code>, <code>Fill</code>, <code>Click</code>,{' '}
                  <code>Navigate</code> — these action verbs are produced by the recorder and are
                  <strong> never edited</strong> by the human. The human only edits intent nouns
                  (business names, values, descriptions).
                </div>
              </div>
            </div>

            {/* Section 3: StepEditor Display */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-desktop" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>StepEditor Display (Human Review Stage)</div>
                  <div className={styles.sectionSubtitle}>Screenshot thumbnail + NL draft + edit</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The StepEditor shows each recorded step with:
                </p>
                <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                  <li><strong>Screenshot thumbnail (80×60)</strong> — click to enlarge (max 800×600)</li>
                  <li><strong>NL draft</strong> — shown in placeholder color (light gray) to signal "this is a draft, edit the nouns"</li>
                  <li><strong>Tooltip on hover</strong> — "Recording inferred: action=select, target.type=select, label='Language'"</li>
                  <li><strong>After edit</strong> — normal color (black) to signal "human-reviewed"</li>
                </ul>

                <div style={{ marginTop: 16, padding: 16, background: '#f8fafd', borderRadius: 8, border: '1px solid #eef2f6', fontFamily: 'monospace', fontSize: 12 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span style={{ fontSize: 24 }}>📷</span>
                    <span style={{ color: '#8c8c8c' }}>Step 3: Select 'English' from 'Language' dropdown</span>
                  </div>
                  <div style={{ marginTop: 8, color: '#6b7280', fontSize: 11 }}>
                    ↑ Placeholder color (draft) — user edits 'Language' → 'Target Language'
                  </div>
                  <div style={{ marginTop: 12, display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span style={{ fontSize: 24 }}>📷</span>
                    <span style={{ color: '#1a1f36', fontWeight: 600 }}>Step 3: Select 'English' from 'Target Language' dropdown</span>
                  </div>
                  <div style={{ marginTop: 8, color: '#6b7280', fontSize: 11 }}>
                    ↑ Normal color (human-reviewed) — action verb "Select" unchanged
                  </div>
                </div>
              </div>
            </div>

            {/* Section 4: Key Design Decisions */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-cogs" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Key Design Decisions</div>
                  <div className={styles.sectionSubtitle}>spec §2.2 — how the workflow is implemented</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Decision</th>
                      <th>Choice</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Screenshot granularity</strong></td>
                      <td>Element-level (clip=bbox) + full-page fallback</td>
                      <td>Element-level shows exactly what was clicked; full-page fallback covers locator failure</td>
                    </tr>
                    <tr>
                      <td><strong>Screenshot storage</strong></td>
                      <td>File system (<code>uploads/recording/{`{runGuid}`}/</code>)</td>
                      <td>Not in DB (large field); DB stores only URL</td>
                    </tr>
                    <tr>
                      <td><strong>Screenshot binding</strong></td>
                      <td><code>step_no</code> (1-based)</td>
                      <td>Recording order is fixed; step_no is a natural primary key</td>
                    </tr>
                    <tr>
                      <td><strong>Screenshot format</strong></td>
                      <td>PNG (lossless)</td>
                      <td>JPG compression blurs text; screenshots are for reading button labels</td>
                    </tr>
                    <tr>
                      <td><strong>After recording</strong></td>
                      <td>Do NOT auto-execute; wait for user to click Run</td>
                      <td>Gives user a chance to review screenshots and edit intent nouns</td>
                    </tr>
                    <tr>
                      <td><strong>Screenshot retention</strong></td>
                      <td>30 days, then auto-cleanup</td>
                      <td>Recording screenshots are temporary evidence, not long-term assets</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <Collapsible title="Technical: 4 Core Changes (spec §2.1)" defaultOpen={false}>
                <div className={styles.card}>
                  <ol style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                    <li><strong>Recorder screenshots each step (MCP Python)</strong> —{' '}
                      <code>recording_manager._on_user_action</code> calls{' '}
                      <code>page.screenshot(clip=element_bbox)</code> after collecting DOM features</li>
                    <li><strong>stop_recording uploads screenshots (MCP → Backend)</strong> —{' '}
                      response includes <code>screenshots: [{`{step_no, base64}`}]</code>; backend saves to{' '}
                      <code>uploads/recording/{`{runGuid}`}/step_{`{N}`}.png</code></li>
                    <li><strong>StepEditor shows thumbnail (Frontend)</strong> —{' '}
                      <code>TestStepItem.screenshotUrl</code> optional; 80×60 thumbnail, click to enlarge</li>
                    <li><strong>No auto-execute after recording (Backend)</strong> —{' '}
                      <code>SetSignal</code> wakes Orchestrator but does not continue; user clicks Run after editing</li>
                  </ol>
                </div>
              </Collapsible>
            </div>

            {/* Section 5: IntentHint → Script Routing */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-route" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>IntentHint → Script Routing (How Execution Consumes Your Edited Nouns)</div>
                  <div className={styles.sectionSubtitle}>context + action + target_type → executor template → &lt;10KB script</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  When you click <strong>Run</strong>, the human-reviewed NL is sent to the LLM, which
                  produces an <code>intent_hint</code> JSON. Execution does <strong>not</strong> run one
                  giant script — it routes the <code>intent_hint</code> to a dedicated executor template
                  based on three fields, then slices the template to keep only the matching branch. The
                  result: a tiny (&lt;10KB) script that runs in a single <code>exec()</code> call.
                </p>

                <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14, color: '#1a1f36' }}>
                  The 3 Routing Fields (from intent_hint)
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Values</th>
                      <th>Determines</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>context</strong></td>
                      <td><code>page</code> / <code>modal</code> / <code>table</code> / <code>form</code></td>
                      <td>Which executor family (page_template / modal_template / table_template / form_template)</td>
                    </tr>
                    <tr>
                      <td><strong>action</strong></td>
                      <td><code>click</code> / <code>navigate</code> / <code>fill</code> / <code>select</code> / <code>verify</code></td>
                      <td>Which ACTION_BLOCK branch inside the template</td>
                    </tr>
                    <tr>
                      <td><strong>target_type</strong></td>
                      <td><code>button</code> / <code>menu_item</code> / <code>input</code> / <code>cell</code> / <code>link</code></td>
                      <td>Which sub-branch is kept after AST slicing (other branches are stripped)</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-compress-arrows-alt" style={{ color: '#0066ff' }} />
                  Script Size After Routing + Slicing (target: &lt;10KB)
                </div>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 13, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    Each <code>(context, action, target_type)</code> tuple produces an independent script.
                    Shared helpers (e.g. <code>_locate_page_button</code>, <code>_prepare_table_context</code>)
                    are pre-compiled into a Python namespace and injected at runtime — the script body only
                    contains the ACTION_BLOCK for the matched branch.
                  </p>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Context</th>
                        <th>Action</th>
                        <th>Target</th>
                        <th>Script Size</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><code>page</code></td>
                        <td><code>click</code></td>
                        <td><code>button</code></td>
                        <td>3.4 KB</td>
                        <td><span style={{ color: '#00a63e', fontWeight: 600 }}>OK</span></td>
                      </tr>
                      <tr>
                        <td><code>page</code></td>
                        <td><code>navigate</code></td>
                        <td><code>menu_item</code></td>
                        <td>6.5 KB</td>
                        <td><span style={{ color: '#00a63e', fontWeight: 600 }}>OK</span></td>
                      </tr>
                      <tr>
                        <td><code>modal</code></td>
                        <td><code>click</code></td>
                        <td><code>button</code></td>
                        <td>3.3 KB</td>
                        <td><span style={{ color: '#00a63e', fontWeight: 600 }}>OK</span></td>
                      </tr>
                      <tr>
                        <td><code>table</code></td>
                        <td><code>click</code></td>
                        <td><code>button</code></td>
                        <td>8.6 KB</td>
                        <td><span style={{ color: '#00a63e', fontWeight: 600 }}>OK</span></td>
                      </tr>
                      <tr>
                        <td><code>table</code></td>
                        <td><code>click</code></td>
                        <td><code>cell</code></td>
                        <td>4.5 KB</td>
                        <td><span style={{ color: '#00a63e', fontWeight: 600 }}>OK</span></td>
                      </tr>
                      <tr>
                        <td><code>form</code></td>
                        <td><code>fill</code></td>
                        <td><code>input</code></td>
                        <td>9.1 KB</td>
                        <td><span style={{ color: '#00a63e', fontWeight: 600 }}>OK</span></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why &lt;10KB Matters</div>
                  Before optimization, a single script was <strong>334KB</strong> (all helpers + all
                  branches + snapshot inlined). At that size, the 30s <code>exec()</code> timeout was
                  regularly hit just on script compilation. Three techniques brought it down:
                  <ul style={{ marginTop: 8, paddingLeft: 20 }}>
                    <li><strong>Helper externalization</strong> — shared helpers pre-compiled into a namespace, injected via <code>loc</code> dict (not in the script text)</li>
                    <li><strong>AST branch slicing</strong> — only the <code>_target_type</code> branch matching the intent is kept; all other branches stripped</li>
                    <li><strong>Snapshot externalization</strong> — <code>_semantic_snapshot</code> JSON (7.6KB) loaded from config at runtime, not inlined</li>
                  </ul>
                </div>
              </div>
            </div>

            {/* Section 6: Three-Layer Routing & Extension Guide */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-layer-group" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Three-Layer Routing &amp; Extension Guide</div>
                  <div className={styles.sectionSubtitle}>
                    What happens when a new <code>(context, action, target_type)</code> tuple appears
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  Routing is <strong>not</strong> a single dispatch — it is three nested layers. Each
                  layer is an exhaustive <code>if/elif/else</code> chain with an explicit failure path
                  that reports the supported values. There is <strong>no silent fallback</strong>:
                  an uncovered tuple fails fast with a clear message, so you always know whether you
                  need to extend a template.
                </p>

                <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14, color: '#1a1f36' }}>
                  The Three Routing Layers
                </div>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Layer</th>
                      <th>Dispatch Field</th>
                      <th>Location</th>
                      <th>Uncovered Behavior</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1. Context</strong></td>
                      <td><code>context</code></td>
                      <td><code>nl_tools_registry.py</code> structured_intent_executor</td>
                      <td><code>failed: context not supported</code> + supported list</td>
                    </tr>
                    <tr>
                      <td><strong>2. Action</strong></td>
                      <td><code>action</code></td>
                      <td>Each template&apos;s top-level <code>if/elif/else</code> on <code>_action</code></td>
                      <td><code>failed: Unsupported action</code> + supported list</td>
                    </tr>
                    <tr>
                      <td><strong>3. Target Type</strong></td>
                      <td><code>target_type</code></td>
                      <td>Inside each action block, <code>_target_type</code> if/elif chain (AST-sliced at build time)</td>
                      <td>Tail <code>else</code> fallback (usually failed or generic click fallback)</td>
                    </tr>
                  </tbody>
                </table>

                <pre
                  style={{
                    background: '#0a1a2f',
                    color: '#7ee787',
                    padding: 16,
                    borderRadius: 6,
                    fontSize: 12,
                    lineHeight: 1.7,
                    overflow: 'auto',
                    margin: '16px 0 0 0',
                  }}
                >{`Layer 1 (nl_tools_registry.py)
  if context == "table":   → TableExecutor
  elif context == "form":  → FormExecutor
  elif context == "page":  → PageExecutor
  elif context == "modal": → ModalExecutor
  else: → FAILED "context not supported. Supported: table, form, page, modal."

Layer 2 (e.g. modal_template.py.tpl)
  if _action == "click":    → click branch
  elif _action == "submit": → submit branch
  elif _action == "verify": → verify branch
  ...
  else: → FAILED "Unsupported action. Supported: click, submit, verify, fill, close, wait."

Layer 3 (inside click branch, before build)
  if _target_type == "button":    → button location chain
  elif _target_type == "menu_item": → menu navigation
  elif _target_type == "link":     → link click
  ...
  else: → tail else fallback (failed or generic click)`}</pre>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-plus-circle" style={{ color: '#0066ff' }} />
                  How to Extend: Three Scenarios
                </div>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 13, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    When the system reports an uncovered tuple, extend <strong>only</strong> the layer
                    whose value is new. Do not touch the other two layers.
                  </p>
                  <table className={styles.guideTable}>
                    <thead>
                      <tr>
                        <th>Scenario</th>
                        <th>What&apos;s New</th>
                        <th>Where to Extend</th>
                        <th>Files to Touch</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td><strong>A. New context</strong> (e.g. <code>sidebar</code>)</td>
                        <td>context</td>
                        <td>Layer 1 only</td>
                        <td>
                          <code>nl_tools_registry.py</code> add <code>elif</code> branch + new{' '}
                          <code>sidebar_executor.py</code> + <code>sidebar_template.py.tpl</code>
                        </td>
                      </tr>
                      <tr>
                        <td><strong>B. Existing context + new action</strong> (e.g. table + <code>drag</code>)</td>
                        <td>action</td>
                        <td>Layer 2 only</td>
                        <td>
                          Add <code>elif _action == "drag":</code> branch in <code>table_template.py.tpl</code> + implement
                        </td>
                      </tr>
                      <tr>
                        <td><strong>C. Existing context+action + new target_type</strong> (e.g. page+click + <code>tab</code>)</td>
                        <td>target_type</td>
                        <td>Layer 3 only</td>
                        <td>
                          Add <code>elif _target_type == "tab":</code> branch in <code>page_template.py.tpl</code> click block
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why No Silent Fallback?</div>
                  A generic &quot;try anything&quot; fallback would make new scenarios{' '}
                  <strong>silently pass with wrong behavior</strong> — the worst failure mode in test
                  automation. Explicit <code>failed + supported list</code> forces you to:{' '}
                  (1) recognize the gap, (2) extend the template intentionally, (3) verify the new
                  branch with a unit test. The error message itself is the extension guide — it
                  tells you exactly what is already supported.
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Can the Cartesian Product Be Exhausted?</div>
                  Yes — <code>context × action × target_type</code> is a finite product. But you do{' '}
                  <strong>not</strong> need to cover every combination — only the ones that appear in
                  real business scenarios. The system covers each layer&apos;s <em>observed</em> values
                  and relies on <code>failed + supported list</code> to surface any gap. When a new
                  tuple appears in a case, the error message tells you which layer to extend.
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 4: CLOSED LOOP WITH C1-FIX
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'closed-loop' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-sync" /> Tab 4 of 8
              </div>
              <h1>Closed Loop with C1-Fix<br />Sediment Verified intent_hint</h1>
              <p className={styles.heroDesc}>
                When an LLM-routed step passes, sediment the verified intent_hint to{' '}
                <code>CapabilityLearned</code> (source=verified_run). Without this fix, every re-run
                hits LLM again (9s/step) — debug hell returns. With the fix, next similar scenario
                hits fast-path (1.5s) with both action and noun correct.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-exclamation-triangle" /> C1 Breakpoint</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-check" /> C1-Fix</span>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-bolt" /> 9s → 1.5s</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: The C1 Breakpoint */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-unlink" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The C1 Breakpoint (Before Fix)</div>
                  <div className={styles.sectionSubtitle}>spec §10.1 — code trace reveals the gap</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The target closed loop is: <strong>record → edit → re-run → sediment → fast-path hit</strong>.
                  But code tracing reveals a breakpoint at step 5: when an LLM-routed step passes,
                  the verified intent_hint is <strong>discarded</strong> — not sedimented to CapabilityLearned.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffa39e', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{C1_BREAKPOINT_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-bug ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Root Cause (OrchestratorStepExecutor L894-911)</div>
                  <code>_currentStepLearnedId</code> is only <code>&gt; 0</code> on fast-path HIT.
                  When fast-path misses → LLM routes → succeeds → <code>_currentStepLearnedId == 0</code>{' '}
                  → does NOT enter <code>StrengthenAsync</code>, and there is no path to create a new
                  CapabilityLearned record. The highest-quality intent_hint is thrown away.
                </div>
              </div>
            </div>

            {/* Section 2: The C1-Fix */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-check-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The C1-Fix: Sediment Verified intent_hint</div>
                  <div className={styles.sectionSubtitle}>Add an else-branch when LLM succeeds but fast-path missed</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  After the existing <code>if (passed && _currentStepLearnedId &gt; 0)</code> block,
                  add an else-branch: <code>if (passed && _currentStepLearnedId == 0)</code>. This
                  upserts a new CapabilityLearned record with <code>source="verified_run"</code>{' '}
                  and the LLM-produced intent_hint.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0d1117', color: '#c9d1d9', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{`if (result.Status == "passed" && _currentStepLearnedId == 0)
{
    /* C1-Fix: fast-path miss but LLM succeeded → sediment the verified intent_hint.
     * This is the HIGHEST quality intent_hint (human-reviewed NL → LLM → execution-verified).
     * Without this, every re-run hits LLM again (9s/step) — debug hell returns. */
    var verifiedHint = ResolveStepIntentHint(step);
    if (verifiedHint != null && !string.IsNullOrEmpty(verifiedHint.Action))
    {
        await _capabilityLearnedBll.UpsertAsync(new CapabilityLearnedEntity{
            Project = ResolveProjectKey(_projectId),
            Context = verifiedHint.Context,
            Action = verifiedHint.Action,
            TargetType = verifiedHint.TargetType,
            Selector = "",   // LLM path has no fixed selector; executor locates dynamically
            IntentHintJson = SerializeIntentHint(verifiedHint),
            Confidence = 0.7m,
            Source = "verified_run",  // ← new source identifier
            HitCount = 0,
        });
    }
}`}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Two Sources in CapabilityLearned</div>
                  After the fix, CapabilityLearned stores two kinds of records:
                  <ul style={{ marginTop: 8, paddingLeft: 20 }}>
                    <li><code>source=recording</code> — recorder-inferred (has selector, quality-gated, confidence=0.7)</li>
                    <li><code>source=verified_run</code> — human-reviewed + LLM + execution-verified (no selector, full intent_hint, confidence=0.7)</li>
                  </ul>
                  Fast-path prefers <code>verified_run</code> because it carries business semantics.
                </div>
              </div>
            </div>

            {/* Section 3: Full Closed Loop Diagram */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-circle-notch" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Full Closed Loop (After C1-Fix)</div>
                  <div className={styles.sectionSubtitle}>spec §10.3 + §12 — the corrected closed loop</div>
                </div>
              </div>

              <div className={styles.card}>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{C1_FIX_CLOSED_LOOP_DIAGRAM}</pre>
              </div>
            </div>

            {/* Section 4: Review Conclusion */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-clipboard-check" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Closed-Loop Review Conclusion</div>
                  <div className={styles.sectionSubtitle}>spec §10.4 — honest assessment</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Closed Loop</th>
                      <th>Current Status</th>
                      <th>After Fix</th>
                      <th>Priority</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1. Record → edit → run → sediment → fast-path</strong></td>
                      <td>❌ Broken at C1 (pass does not sediment)</td>
                      <td>✅ Works after C1-Fix</td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>P0 (this spec)</span></td>
                    </tr>
                    <tr>
                      <td><strong>2. Recording helps autoheal</strong></td>
                      <td>⚠️ Main line works (fast-path → no fail); fallback broken</td>
                      <td>Phase 2 fix</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>P1 (future)</span></td>
                    </tr>
                    <tr>
                      <td><strong>3. Recording screenshots help autoheal visual location</strong></td>
                      <td>❌ Not implemented</td>
                      <td>Phase 3 fix</td>
                      <td><span className={`${styles.tag} ${styles.tagGrey}`}>P2 (future)</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Honest Conclusion</div>
                  The screenshot + human-review part of this spec <strong>can be developed</strong> without
                  changing the existing sedimentation chain. But <strong>C1-Fix must be added in parallel</strong>{' '}
                  (sediment verified_run intent_hint after re-run passes), otherwise the goal of
                  "record once, never re-record" cannot be achieved. C2 (autoheal queries recording)
                  is deferred to a future spec — the current fast-path main line is sufficient.
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 5: SELECTOR QUALITY GATE
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'selector-gate' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-shield-alt" /> Tab 5 of 7
              </div>
              <h1>Selector Quality Gate<br />6 Unstable Patterns Filtered</h1>
              <p className={styles.heroDesc}>
                Recording captures selectors, but not all selectors are stable. A quality gate filters
                out 6 unstable patterns (dynamic ID, hashed class, container selector, bare tag, transient
                class, dynamic text) before they sediment to <code>recording.gen.yaml</code>. Only
                semantic selectors survive.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-filter" /> 6 Patterns Rejected</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-check" /> Semantic Accepted</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: The 6 Unstable Patterns */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-ban" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The 6 Unstable Selector Patterns</div>
                  <div className={styles.sectionSubtitle}>Filtered out before sedimentation</div>
                </div>
              </div>

              <div className={styles.card}>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffa39e', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{SELECTOR_QUALITY_GATE_DIAGRAM}</pre>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Pattern</th>
                      <th>Example</th>
                      <th>Why Rejected</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td><strong>Dynamic ID</strong></td>
                      <td><code>#react-uid-1234abc</code></td>
                      <td>Changes per render; framework-generated unique ID</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><strong>Hashed class</strong></td>
                      <td><code>.css-1a2b3c</code></td>
                      <td>Build-hash generated; not stable across builds</td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td><strong>Container selector</strong></td>
                      <td><code>div &gt; div &gt; button</code></td>
                      <td>Depends on DOM hierarchy; brittle when layout changes</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><strong>Bare tag</strong></td>
                      <td><code>button</code></td>
                      <td>Matches every button on the page; not specific</td>
                    </tr>
                    <tr>
                      <td>5</td>
                      <td><strong>Transient class</strong></td>
                      <td><code>.is-loading .active</code></td>
                      <td>State-based; disappears when loading completes</td>
                    </tr>
                    <tr>
                      <td>6</td>
                      <td><strong>Dynamic text</strong></td>
                      <td><code>:has-text("2024-Q1")</code></td>
                      <td>Data-bound; breaks when data changes (e.g., next quarter)</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* Section 2: Accepted Semantic Selectors */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-check-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Accepted: Semantic Selectors</div>
                  <div className={styles.sectionSubtitle}>Stable across renders and builds</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Selector Type</th>
                      <th>Example</th>
                      <th>Why Stable</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>aria-label</strong></td>
                      <td><code>[aria-label="Submit"]</code></td>
                      <td>Explicitly set by developers; semantic intent</td>
                    </tr>
                    <tr>
                      <td><strong>role + name</strong></td>
                      <td><code>role=button[name="Submit"]</code></td>
                      <td>WAI-ARIA standard; stable across UI frameworks</td>
                    </tr>
                    <tr>
                      <td><strong>Stable class</strong></td>
                      <td><code>.el-button.login-btn</code></td>
                      <td>Developer-defined; not build-hash generated</td>
                    </tr>
                    <tr>
                      <td><strong>label[for]</strong></td>
                      <td><code>label[for="username"]</code></td>
                      <td>Explicit label-element binding; semantic</td>
                    </tr>
                    <tr>
                      <td><strong>data-testid</strong></td>
                      <td><code>[data-testid="submit-btn"]</code></td>
                      <td>Test-only attribute; stable and explicit</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why the Gate Matters</div>
                  If unstable selectors sediment to <code>recording.gen.yaml</code>, they break on the
                  next render or build — causing fast-path misses and re-introducing debug hell. The
                  gate ensures only stable, semantic selectors enter the sedimentation chain.
                </div>
              </div>
            </div>

            {/* Section 3: Sedimentation Flow */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-filter" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Sedimentation Flow with Quality Gate</div>
                  <div className={styles.sectionSubtitle}>Record → gate → sediment → fast-path</div>
                </div>
              </div>

              <div className={styles.card}>
                <ol style={{ fontSize: 13, color: '#333', lineHeight: 2.0, paddingLeft: 20 }}>
                  <li><strong>Record</strong> — JS listener captures selector from DOM</li>
                  <li><strong>Gate</strong> — quality check rejects 6 unstable patterns</li>
                  <li><strong>Sediment</strong> — stable selectors write to <code>recording.gen.yaml</code>{' '}
                    and <code>CapabilityLearned</code> (source=recording)</li>
                  <li><strong>Fast-path</strong> — next run queries <code>CapabilityLearned</code>, hits → 1.5s</li>
                  <li><strong>Miss</strong> — unstable selectors did not sediment → fast-path miss → LLM → 9s</li>
                </ol>
              </div>

              <Collapsible title="Technical: write_learned Quality Gate Implementation" defaultOpen={false}>
                <div className={styles.card}>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                    The <code>write_learned</code> function in the recorder runs the selector through
                    the quality gate before calling <code>CapabilityLearnedWriter.UpsertAsync</code>.
                    Rejected selectors are logged but not sedimented — they still appear in the NL draft
                    for human review, but do not pollute the fast-path cache.
                  </p>
                  <ul style={{ fontSize: 13, color: '#555', lineHeight: 1.8, paddingLeft: 20, marginTop: 8 }}>
                    <li>Dynamic ID: regex <code>{'#&ast;-uid-\\d+'}</code> → reject</li>
                    <li>Hashed class: regex <code>{'\\.css-[a-z0-9]{6,}'}</code> → reject</li>
                    <li>Container selector: depth &gt; 2 levels → reject</li>
                    <li>Bare tag: no class/id/attribute → reject</li>
                    <li>Transient class: contains <code>is-loading</code>, <code>active</code>, <code>disabled</code> → reject</li>
                    <li>Dynamic text: <code>:has-text()</code> with date-like patterns → reject</li>
                  </ul>
                </div>
              </Collapsible>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 6: WHAT RECORDING CAN / CANNOT DO
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'limits' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-balance-scale" /> Tab 6 of 7
              </div>
              <h1>What Recording Can &amp; Cannot Do<br />An Honest Assessment</h1>
              <p className={styles.heroDesc}>
                Recording captures DOM, selectors, and locators — but it cannot capture business intent,
                wait timing, implicit popups, linked dependencies, or verification intent. This tab is
                an honest assessment of recording's boundaries, so users know what to edit manually.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-check" /> Can: DOM + Selectors</span>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-times" /> Cannot: Intent + Timing</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: What Recording Can Do */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-check-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>What Recording Can Do</div>
                  <div className={styles.sectionSubtitle}>spec §0.1 — pain points recording solves</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Pain Point</th>
                      <th>How Recording Solves It</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td><strong>LLM routing is slow (9s/step)</strong></td>
                      <td>Recording produces stable selectors → CapabilityLearned → fast-path hit (1.5s)</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><strong>New project cold start</strong></td>
                      <td>5-10 minutes of recording accumulates a batch of selectors — faster than hand-writing the semantic layer</td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td><strong>Gap discovery</strong></td>
                      <td>During recording, active probe discovers missing builders → reported to Gap table</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><strong>User behavior restoration</strong></td>
                      <td>Provides developers a factual list of "what the user actually did"</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-thumbs-up ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Recording's Core Capability</div>
                  Recording is excellent at capturing <strong>DOM structure, selectors, and locators</strong> —
                  the "what" and "where" of user actions. Combined with screenshots, it provides
                  visual evidence for human review.
                </div>
              </div>
            </div>

            {/* Section 2: What Recording Cannot Do */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-times-circle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>What Recording Cannot Do</div>
                  <div className={styles.sectionSubtitle}>spec §0.2 — honest limitations</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Limitation</th>
                      <th>Root Cause</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td><strong>Cannot capture business intent</strong></td>
                      <td>DOM has <code>action+selector</code>, but not the "why" of "user clicked submit button"</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><strong>Cannot capture wait timing</strong></td>
                      <td>User knows "wait for list to load then click next row"; recording only records "clicked"</td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td><strong>Cannot handle implicit popups</strong></td>
                      <td>User dismisses popups casually; recording does not record this step</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><strong>Cannot capture linked dependencies</strong></td>
                      <td>Field A filled → B becomes enabled; recording records two independent fills</td>
                    </tr>
                    <tr>
                      <td>5</td>
                      <td><strong>Cannot capture verification intent</strong></td>
                      <td>User "glances at the title to check" is visual inspection; not recorded</td>
                    </tr>
                    <tr>
                      <td>6</td>
                      <td><strong>Dynamic content expires</strong></td>
                      <td>Recording records <code>:has-text("2024-Q1")</code>; data changes → selector expires</td>
                    </tr>
                    <tr>
                      <td>7</td>
                      <td><strong>Recording environment ≠ execution environment</strong></td>
                      <td>Browser state, routing, popups may differ between record and run</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The Honest One-Liner</div>
                  "Recording captures DOM/selectors/locators but cannot capture business intent, wait
                  timing, implicit popups, linked dependencies, or verification intent." — This is why
                  human-in-the-loop review is essential: the human adds what recording cannot.
                </div>
              </div>
            </div>

            {/* Section 3: Three Breakpoints of the Original Vision */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-link" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Three Breakpoints of the Original Vision</div>
                  <div className={styles.sectionSubtitle}>spec §0.3 — why "auto-sediment complete capability" failed</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Breakpoint</th>
                      <th>Description</th>
                      <th>Impact</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1. Recording ≠ business intent</strong></td>
                      <td>Recording produces <code>action+selector</code>; execution needs <code>intent_hint</code> with label, target_type, business semantics</td>
                      <td>LLM adds business semantics in NL → intent_hint; recording skips NL → intent_hint lacks business semantics</td>
                    </tr>
                    <tr>
                      <td><strong>2. Recording ≠ execution state</strong></td>
                      <td>Recording state is "where the user operated to"; execution state is "where the script ran from the start"</td>
                      <td>Recorded selector may not match in execution state (popup blocking, element not loaded)</td>
                    </tr>
                    <tr>
                      <td><strong>3. Recording cannot self-heal</strong></td>
                      <td>Recording is a snapshot; page changes → selector expires → recording does not know</td>
                      <td>Needs re-recording when page layout changes</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <Collapsible title="Repositioning: Human-in-the-Loop (spec §0.4)" defaultOpen={false}>
                <div className={styles.card}>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                    <strong>Old promise:</strong> Recording auto-sediments complete capability (including business intent).
                  </p>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8, marginTop: 8 }}>
                    <strong>Actual boundary:</strong> Recording is an <strong>LLM routing accelerator</strong> +{' '}
                    <strong>user behavior fact list</strong>, not a replacement for NL steps.
                  </p>
                  <p style={{ fontSize: 13, color: '#1a1f36', lineHeight: 1.8, marginTop: 12, fontWeight: 600 }}>
                    Human-in-the-Loop positioning (this spec's core):
                  </p>
                  <ul style={{ fontSize: 13, color: '#555', lineHeight: 1.8, paddingLeft: 20, marginTop: 8 }}>
                    <li>Recording = <strong>coach guides once + screenshot evidence + human edits intent + re-run</strong></li>
                    <li>Does not pursue "auto-sediment complete capability"</li>
                    <li>Provides "operational facts + visual evidence" so users edit intent correctly before running</li>
                  </ul>
                </div>
              </Collapsible>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 7: CROSS-PLATFORM CAPABILITY
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'cross-platform' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-globe" /> Tab 7 of 8
              </div>
              <h1>Cross-Platform Capability<br />Beyond Web — Semantic Layer is Portable</h1>
              <p className={styles.heroDesc}>
                Playwright only tests Web, but your <strong>semantic layer</strong> is platform-agnostic.
                Swap the executor adapter (Playwright → Appium → WinAppDriver), and the same intent
                definitions can test native apps and desktop. The semantic layer is the true cross-platform asset.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-check" /> Web: Playwright</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-mobile-alt" /> Mobile: Appium</span>
                <span className={`${styles.tag} ${styles.tagGrey}`}><i className="fas fa-desktop" /> Desktop: WinAppDriver</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: Playwright Capability Matrix */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-table" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Playwright Capability Matrix</div>
                  <div className={styles.sectionSubtitle}>What Playwright supports today</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Platform</th>
                      <th>Supported</th>
                      <th>Note</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Web (Desktop)</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                      <td>Playwright native — Chromium / Firefox / WebKit</td>
                    </tr>
                    <tr>
                      <td><strong>Mobile Web</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>YES</span></td>
                      <td>Playwright device emulation + responsive viewport</td>
                    </tr>
                    <tr>
                      <td><strong>Native App (iOS / Android)</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>NO</span></td>
                      <td>Use Appium adapter (semantic layer can be reused)</td>
                    </tr>
                    <tr>
                      <td><strong>Desktop Native (Win / macOS)</strong></td>
                      <td><span className={`${styles.tag} ${styles.tagRed}`}>NO</span></td>
                      <td>Use WinAppDriver / macOS adapter</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            {/* Section 2: Why the Semantic Layer is Cross-Platform */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-lightbulb" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Why the Semantic Layer is Cross-Platform</div>
                  <div className={styles.sectionSubtitle}>Intent describes "what the user wants", not "browser DOM"</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The semantic definition (<code>IntentHint</code>) describes <strong>"what the user wants to do"</strong>,
                  not the underlying DOM or native control tree. The executor is responsible for
                  translating the semantic Locator into platform-native API calls.
                </p>
                <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20 }}>
                  <li><code>Intent</code>: <code>fill + "Username" + context: form</code> (platform-agnostic)</li>
                  <li><code>Locator</code>: <code>{`{ label: "Username", container: ".el-form" }`}</code> (semantic description, not a specific API)</li>
                  <li>The executor translates the semantic Locator into platform-native API calls</li>
                </ul>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why You Test "User Behavior", Not "Browser DOM"</div>
                  This is why swapping executors does not require changing test cases — you test
                  "user behavior" (fill, click, select), not "browser DOM" (CSS selectors, event
                  listeners). The semantic layer is the true cross-platform asset.
                </div>
              </div>
            </div>

            {/* Section 3: Executor Adapter Pattern */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Executor Adapter Pattern Architecture</div>
                  <div className={styles.sectionSubtitle}>Semantic layer is platform-agnostic; executors are swappable</div>
                </div>
              </div>

              <div className={styles.card}>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#d3adf7', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{CROSS_PLATFORM_DIAGRAM}</pre>
              </div>

              <Collapsible title="How ActionCodegen Maps to the Adapter Pattern" defaultOpen={false}>
                <div className={styles.card}>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                    The existing <code>action_codegen.py</code> <code>_ACTION_BUILDERS</code> registry
                    is the prototype of the adapter pattern:
                  </p>
                  <ul style={{ fontSize: 13, color: '#555', lineHeight: 1.8, paddingLeft: 20, marginTop: 8 }}>
                    <li><code>register_action_builder(context, action, builder)</code> — registers an executor for a context</li>
                    <li><code>get_action_builder(context, action)</code> — queries and invokes the matching builder</li>
                    <li><code>build_sample_code</code> — routing layer: prefer registered builder, fallback otherwise</li>
                  </ul>
                  <p style={{ fontSize: 13, color: '#6b7280', lineHeight: 1.8, marginTop: 12 }}>
                    When Appium is integrated in the future, just register{' '}
                    <code>"appium:click"</code> etc. builders — the semantic layer (IntentHint / Locator)
                    is fully reused.
                  </p>
                </div>
              </Collapsible>

              <Collapsible title="config_loader Deep-Merge and Cross-Platform" defaultOpen={false}>
                <div className={styles.card}>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                    <code>get_semantic_snapshot</code> already supports LMSL (DB-first) + yaml fallback:
                  </p>
                  <ul style={{ fontSize: 13, color: '#555', lineHeight: 1.8, paddingLeft: 20, marginTop: 8 }}>
                    <li><strong>Web:</strong> <code>recording.gen.yaml</code> records CSS selectors</li>
                    <li><strong>App (future):</strong> <code>appium.gen.yaml</code> records native control resource-id</li>
                    <li>The semantic layer does not care if the selector is CSS, XPath, or resource-id — they are all "map data"</li>
                  </ul>
                  <p style={{ fontSize: 13, color: '#6b7280', lineHeight: 1.8, marginTop: 12 }}>
                    This is why <code>config_loader</code>'s deep-merge design natively supports multi-platform extension.
                  </p>
                </div>
              </Collapsible>
            </div>

            {/* Section 4: Summary */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-flag-checkered" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Cross-Platform Summary</div>
                  <div className={styles.sectionSubtitle}>The semantic layer is the true asset</div>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>One-Line Summary</div>
                  <strong>Playwright cannot test native apps, but your semantic layer can.</strong>{' '}
                  The semantic layer is the true cross-platform asset; the executor is just a replaceable
                  "hand" — swap the hand, keep the brain.
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 8: RECORDER SELECTOR-FIRST LOCATION
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'selector-first' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-crosshairs" /> Tab 8 of 8
              </div>
              <h1>Recorder Selector-First Location<br />From Pattern-Guessing to Recorder-Captured Locator</h1>
              <p className={styles.heroDesc}>
                The recorder already captures CSS selectors at click time — but execution templates
                never read them. This tab documents the 6 architectural breakpoints, the{' '}
                <code>recorded_locator</code> data structure, the 4-strategy location chain, and
                the closed loop from recording to handwritten NL lookup.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-bug" /> 6 Breakpoints</span>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-database" /> recorded_locator</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-link" /> 4-Strategy Chain</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-shield-alt" /> 5s Timeout Cap</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: The 6 Architecture Breakpoints */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-bug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The 6 Architecture Breakpoints</div>
                  <div className={styles.sectionSubtitle}>What was broken before the selector-first refactor</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  A deep audit of the recording → execution pipeline revealed <strong>six interlocking
                  breakpoints</strong>. Each one alone causes intermittent step failures; together they
                  created the "every new UI pattern needs a custom <code>_locate_xxx</code> function"
                  treadmill. The fix is not more patches — it is a structural change that makes the
                  recorder's captured selector the <strong>first-priority location strategy</strong>.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffa39e', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{SIX_BREAKPOINTS_DIAGRAM}</pre>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Breakpoint</th>
                      <th>Root Cause</th>
                      <th>Impact</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td><strong>Selector captured but never used</strong></td>
                      <td>Template parses <code>_semantic</code> and ignores <code>target.selector</code></td>
                      <td>Recorder's knowledge discarded at execution time</td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><strong>Strategy explosion (7 <code>_locate_xxx</code> funcs)</strong></td>
                      <td>Each new UI pattern needs a hand-written locator + 4-place wiring</td>
                      <td>Unmaintainable pattern-guessing treadmill</td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td><strong>EAD table empty</strong></td>
                      <td>Recorded locator never sedimented to <code>ElementAliasDictionary</code></td>
                      <td>Handwritten NL steps cannot look up recorded elements</td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><strong>Manual <code>_ALL_HELPERS</code> footgun</strong></td>
                      <td>Helper exists in template but omitted from registry → silently trimmed</td>
                      <td>Execution fails with "function not defined"</td>
                    </tr>
                    <tr>
                      <td>5</td>
                      <td><strong>LLM 30s × 4 = 120s cascading waits</strong></td>
                      <td>LLM retry scripts nest 4× <code>wait_for(state=visible, timeout=30000)</code></td>
                      <td>Entire step timeout budget consumed on missing elements</td>
                    </tr>
                    <tr>
                      <td>6</td>
                      <td><strong>Playwright doesn't recognize non-standard UI</strong></td>
                      <td>Icon-only buttons, clickable cards, tooltip-only buttons have no text/aria</td>
                      <td>NL-driven location fails completely on these patterns</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-exclamation-circle ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The Treadmill Pattern</div>
                  Each new UI pattern (icon-only button, clickable card, tooltip button) required writing
                  a new <code>_locate_xxx</code> function and wiring it through 4 places (template /
                  <code>_ALL_HELPERS</code> / click branch / AST whitelist). Forget any one place →
                  silent failure. This is <strong>not sustainable</strong> — the fix is to use the
                  selector the recorder already captured.
                </div>
              </div>
            </div>

            {/* Section 2: Root Cause — Captured But Never Used */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-unlink" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Root Cause: Captured But Never Used</div>
                  <div className={styles.sectionSubtitle}>Execution re-derives DOM from NL text instead of using the recorder's selector</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The most counter-intuitive discovery: <strong>the recorder already captures a CSS
                  selector</strong> via <code>buildSelector()</code> in <code>recording_manager.py</code>,
                  and <code>nl_converter.py</code> stores it in <code>target.selector</code>. But
                  <strong> the execution template never reads <code>target.selector</code></strong>.
                  Instead, it re-derives the DOM element from NL text (label, tooltip, icon class) —
                  which fails completely for icon-only buttons that have no text to match.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffd591', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{SELECTOR_GAP_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>The Structural Fix</div>
                  Make the recorder's captured selector the <strong>first-priority location strategy</strong>
                  in the click/fill/select branches. On hit → use it directly. On miss → fall through
                  to existing NL-driven <code>_locate_xxx</code> strategies as fallback. This eliminates
                  the "treadmill" while preserving backwards compatibility.
                </div>
              </div>
            </div>

            {/* Section 3: recorded_locator Data Structure */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-database" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>The recorded_locator Data Structure</div>
                  <div className={styles.sectionSubtitle}>5 fields capturing everything needed to re-locate the element</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The recorder now captures a richer <code>recorded_locator</code> object at every
                  click/fill/select event. For elements with stable identifiers (<code>data-testid</code>,
                  <code>aria-label</code>, stable <code>#id</code>), <code>css_selector</code> alone is
                  sufficient. For icon-only buttons with no stable identifier,{' '}
                  <code>ordinal_index</code> + <code>container_anchor</code> become the primary
                  locator and <code>css_selector</code> is a hint.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#69c0ff', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{RECORDED_LOCATOR_STRUCTURE}</pre>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Type</th>
                      <th>Example</th>
                      <th>When It's Primary</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><code>css_selector</code></td>
                      <td>string</td>
                      <td><code>button.inline-flex.items-center</code></td>
                      <td>When it contains <code>#id</code>, <code>[data-testid</code>, <code>[aria-label</code>, or <code>:has-text(...)</code></td>
                    </tr>
                    <tr>
                      <td><code>ordinal_index</code></td>
                      <td>int</td>
                      <td><code>2</code> (3rd button among siblings)</td>
                      <td>When <code>css_selector</code> matches multiple buttons</td>
                    </tr>
                    <tr>
                      <td><code>depth_path</code></td>
                      <td>string</td>
                      <td><code>main&gt;div:nth-child(3)&gt;button:nth-child(2)</code></td>
                      <td>When <code>css_selector</code> is fragile to class name changes</td>
                    </tr>
                    <tr>
                      <td><code>composite_key</code></td>
                      <td>string</td>
                      <td><code>button|inline-flex.items-center|2|QA Mul</code></td>
                      <td>For EAD deduplication + handwritten NL lookup</td>
                    </tr>
                    <tr>
                      <td><code>container_anchor</code></td>
                      <td>object</td>
                      <td><code>{`{heading:"QA Multiplier", card_selector:"div.rounded-lg:has(h3:has-text(\"QA\"))"}`}</code></td>
                      <td>For icon-only buttons inside a named card</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why 5 Fields Instead of Just CSS Selector?</div>
                  CSS selectors are not always unique. An icon-only "Edit" button shares the same
                  <code> button.inline-flex.items-center</code> class with 4+ other buttons on the same
                  page. Adding <code>ordinal_index</code> + <code>container_anchor</code> disambiguates
                  which one. The 4-strategy chain tries them in order of resilience.
                </div>
              </div>
            </div>

            {/* Section 4: 4-Strategy Location Chain */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-link" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>_locate_by_recorded_locator — 4-Strategy Chain</div>
                  <div className={styles.sectionSubtitle}>From most-specific to most-resilient, with fallthrough</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The new <code>_locate_by_recorded_locator</code> function is inserted as the{' '}
                  <strong>FIRST strategy</strong> in the click/fill/select branches. It tries 4
                  sub-strategies in order: (1) semantic CSS selector, (2) container anchor + ordinal,
                  (3) depth path, (4) CSS selector + ordinal index. On any hit → return the locator.
                  On all-miss → fall through to existing NL-driven strategies.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#95de64', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{LOCATOR_STRATEGY_CHAIN}</pre>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Strategy</th>
                      <th>When It Wins</th>
                      <th>Resilience</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td><strong>css_selector</strong></td>
                      <td>Has <code>#id</code> / <code>[data-testid</code> / <code>:has-text(...)</code></td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>HIGH (semantic)</span></td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td><strong>container_anchor + ordinal</strong></td>
                      <td>Icon-only button inside a named card</td>
                      <td><span className={`${styles.tag} ${styles.tagBlue}`}>MEDIUM (card-scoped)</span></td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td><strong>depth_path</strong></td>
                      <td>CSS selector fragile, DOM structure stable</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>MEDIUM (structural)</span></td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td><strong>css_selector + ordinal_index</strong></td>
                      <td>Last resort — Nth match among CSS matches</td>
                      <td><span className={`${styles.tag} ${styles.tagGrey}`}>LOW (positional)</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Graceful Degradation, Not All-or-Nothing</div>
                  When the page structure changes since recording, <code>_locate_by_recorded_locator</code>
                  returns <code>None</code> after exhausting all 4 strategies. The template then falls
                  through to existing <code>_locate_shadcn_button</code> → <code>_locate_icon_button</code>{' '}
                  → <code>_locate_clickable_card</code>. If all NL-driven strategies also fail, the step
                  fails and the LLM retry path engages. <strong>No regression risk</strong>.
                </div>
              </div>
            </div>

            {/* Section 5: End-to-End Data Flow */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-sitemap" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>End-to-End Data Flow</div>
                  <div className={styles.sectionSubtitle}>5-stage pipeline from recording to EAD sedimentation</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The <code>recorded_locator</code> object flows through 5 stages, each with explicit
                  preservation logic. The critical insight: every stage must <strong>preserve</strong>{' '}
                  the field, not transform it. LLM refinement is allowed to add business semantics but
                  must not drop the captured locator — <code>_restore_recorded_locator</code> programmatically
                  copies it back after LLM output.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#d3adf7', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{SELECTOR_FIRST_FLOW_DIAGRAM}</pre>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Stage</th>
                      <th>File</th>
                      <th>What Happens</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1. Record</strong></td>
                      <td><code>recording_manager.py</code></td>
                      <td>JS <code>getOrdinalIndex</code> + <code>getDepthPath</code> + <code>buildCompositeKey</code> → <code>features.recorded_locator</code></td>
                    </tr>
                    <tr>
                      <td><strong>2. NL Convert</strong></td>
                      <td><code>nl_converter.py</code></td>
                      <td><code>_attach_recorded_locator</code> copies into <code>IntentHint.target.semantic_locator.recorded_locator</code>; <code>_restore_recorded_locator</code> re-injects after LLM refinement</td>
                    </tr>
                    <tr>
                      <td><strong>3. C# Backend</strong></td>
                      <td><code>OrchestratorModels.cs</code> + <code>OrchestratorEngine.cs</code></td>
                      <td><code>IntentHintParser.Parse</code> → <code>SemanticLocator.RecordedLocator</code>; <code>PreserveRecorderFieldsThroughStandardization</code> keeps it through Run Standard regeneration</td>
                    </tr>
                    <tr>
                      <td><strong>4. Template</strong></td>
                      <td><code>page_template.py.tpl</code></td>
                      <td>Parses <code>_recorded_locator = _semantic.get("recorded_locator")</code>; click branch calls <code>_locate_by_recorded_locator(locator)</code> FIRST</td>
                    </tr>
                    <tr>
                      <td><strong>5. Sediment</strong></td>
                      <td>On pass → <code>UpsertAsync</code></td>
                      <td><code>composite_key</code> + <code>recorded_locator</code> written to EAD table; future handwritten NL steps look up by composite_key</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <Collapsible title="Bridge Gap Fix: RecordStepItem → TestStepComplete" defaultOpen={false}>
                <div className={styles.card}>
                  <p style={{ fontSize: 13, color: '#333', lineHeight: 1.8 }}>
                    A bridge gap was discovered during implementation: the MCP <code>intent_hint</code> JSON
                    (containing <code>recorded_locator</code> and <code>container_anchor</code>) had no
                    corresponding field in the C# <code>RecordedStepItem</code> DTO. <code>ConvertToTestSteps</code>{' '}
                    only mapped 5 fields (StepNo / Action / Expectation / Parameter / VerifyWarning),
                    causing <code>intent_hint</code> to be <strong>silently dropped</strong>.
                  </p>
                  <p style={{ fontSize: 13, color: '#1a1f36', lineHeight: 1.8, marginTop: 12, fontWeight: 600 }}>
                    Fix (Phase 8a):
                  </p>
                  <ul style={{ fontSize: 13, color: '#555', lineHeight: 1.8, paddingLeft: 20, marginTop: 8 }}>
                    <li><code>RecordedStepItem.cs</code>: added <code>IntentHint</code> string property</li>
                    <li><code>OrchestratorStepExecutor.ParseRecordedStepsFromMcpResponse</code>: maps <code>action["intent_hint"]</code> → <code>RecordedStepItem.IntentHint</code></li>
                    <li><code>ConvertToTestSteps</code>: maps <code>IntentHint = item.IntentHint ?? ""</code></li>
                    <li>Frontend: <code>TestStepItem.IntentHint</code> in <code>useStepEditor.ts</code> + <code>useRecordingPoller.ts</code></li>
                  </ul>
                </div>
              </Collapsible>
            </div>

            {/* Section 6: Automatic Helper Discovery */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                  <i className="fas fa-magic" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Automatic Helper Discovery</div>
                  <div className={styles.sectionSubtitle}>Killing the manual _ALL_HELPERS footgun via AST scan</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  The manual <code>_ALL_HELPERS</code> list was a footgun: when an engineer added a new
                  helper function to the template but forgot to add it to <code>_ALL_HELPERS</code>,
                  the helper was <strong>silently trimmed</strong> during rendering — execution would
                  later fail with "function not defined". The fix replaces the manual list with
                  automatic AST discovery: scan the template for <code>async def _xxx(</code> patterns
                  and auto-register them.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#13c2c2', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{AUTO_DISCOVERY_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#0066ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>What Stays Manual vs What Becomes Automatic</div>
                  <ul style={{ marginTop: 8, paddingLeft: 20 }}>
                    <li><strong>Automatic</strong>: which <code>async def _xxx</code> functions exist in the template</li>
                    <li><strong>Still manual</strong>: <code>_ACTION_HELPER_NAMES</code> mapping (which helpers belong to which action — click / fill / select / verify). This encodes <em>intent</em>, not just existence.</li>
                  </ul>
                </div>
              </div>
            </div>

            {/* Section 7: LLM Script Timeout Cap */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-stopwatch" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>LLM Script Timeout Cap</div>
                  <div className={styles.sectionSubtitle}>Eliminating 120s cascading waits via AST validation</div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  Diagnosis of the "Step 4 takes 60 seconds" symptom revealed that LLM retry scripts
                  generated 4 nested <code>wait_for(state="visible", timeout=30000)</code> calls. Total
                  wait = 120 seconds, which equals the step's 2-minute timeout budget — leaving zero
                  time for the actual action. The fix enforces a <strong>5-second ceiling</strong> on
                  all <code>timeout=</code> keyword arguments via AST validation in{' '}
                  <code>_validate_generated_script</code>.
                </p>
                <pre style={{ fontFamily: 'monospace', fontSize: 12, lineHeight: 1.6, background: '#0a1a2f', color: '#ffd591', padding: 20, borderRadius: 8, overflowX: 'auto', margin: 0 }}>{TIMEOUT_CAP_DIAGRAM}</pre>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#00a63e' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Result: 100s Saved for Actual Execution</div>
                  With the 5s cap, 4 waits = 20s maximum, leaving 100s for the actual click/fill/select
                  action. Steps that previously timed out at 120s now complete in ~5-10s. The AST
                  validation catches the cascading 30s × 4 pattern and re-prompts the LLM with the
                  corrected constraint.
                </div>
              </div>
            </div>

            {/* Section 8: Summary — What Changed */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-flag-checkered" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Summary — What Changed</div>
                  <div className={styles.sectionSubtitle}>7 requirements addressing 6 breakpoints</div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th>Requirement</th>
                      <th>Breakpoint(s) Fixed</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>Recorded Locator Capture</strong></td>
                      <td>#1, #6</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Done</span></td>
                    </tr>
                    <tr>
                      <td><strong>Recorded Locator in IntentHint</strong></td>
                      <td>#1</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Done</span></td>
                    </tr>
                    <tr>
                      <td><strong>Template Uses Recorded Locator First</strong></td>
                      <td>#1, #2, #6</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Done</span></td>
                    </tr>
                    <tr>
                      <td><strong>Automatic Helper Discovery</strong></td>
                      <td>#4</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Done</span></td>
                    </tr>
                    <tr>
                      <td><strong>LLM Script Timeout Cap</strong></td>
                      <td>#5</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Done</span> (AST validation)</td>
                    </tr>
                    <tr>
                      <td><strong>EAD Sedimentation of Recorded Locator</strong></td>
                      <td>#3</td>
                      <td><span className={`${styles.tag} ${styles.tagOrange}`}>Pending run validation</span></td>
                    </tr>
                    <tr>
                      <td><strong>Click Branch Location Priority Chain</strong></td>
                      <td>#1, #2</td>
                      <td><span className={`${styles.tag} ${styles.tagGreen}`}>Done</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>What's Still Pending (Needs Re-recording)</div>
                  The closed-loop sedimentation (EAD table population) requires an actual run to
                  validate: re-record Step 4 (icon-only "Edit Multiplier" button) → Run Standard →
                  verify <code>_locate_by_recorded_locator</code> succeeds → verify EAD table gains
                  an entry. The code paths are implemented; the runtime evidence is pending.
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB 9: TWO WALLS -- 传统测试框架的两堵墙
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'two-walls' && (
        <>
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-grip-lines" /> Tab 9 of 9
              </div>
              <h1>传统测试框架的<br />两堵墙</h1>
              <p className={styles.heroDesc}>
                测试用例经常"写得出但跑不稳"。根源在于两堵墙：
                <strong>跨步骤状态验证</strong>（verify 引用不了前一步的元素状态）
                和 <strong>无标签控件定位</strong>（每加一个新控件要改 4 处代码）。
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagRed}`}><i className="fas fa-link" /> Gap 1: State</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-tag" /> Gap 2: No-Label</span>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-clock" /> 高复杂度 case</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 一: 问题本质：传统测试框架的两堵墙 */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-fire" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>一、问题本质：传统测试框架的两堵墙</div>
                  <div className={styles.sectionSubtitle}>为什么这两堵墙这么难打通</div>
                </div>
              </div>

              {/* Intro card: why these walls are hard */}
              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                  传统测试框架（Playwright + LLM 路由 + NL 步骤）在 80% 的场景下工作良好，
                  但有两堵墙挡住了高复杂度 case 的打通。这两堵墙的本质
                  <strong>不是工具问题</strong>，而是
                  <strong>"测试用例的状态机"与"被测页面的状态机"对齐困难</strong>。
                </p>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 0 }}>
                  传统框架的两个隐含假设被打碎：
                  <br />
                  <strong>假设 1</strong>：每一步可独立验证（无跨步依赖）—— 在 toggle + verify 场景下崩溃
                  <br />
                  <strong>假设 2</strong>：控件有 accessible name 唯一确定 —— 在 shadcn 等无 label 组件库下崩溃
                </p>
              </div>

              {/* Gap 1 card */}
              <div className={styles.card}>
                <h3 style={{ color: '#d32f2f', marginBottom: 12, fontSize: 18, fontWeight: 600 }}>
                  <i className="fas fa-link" style={{ marginRight: 8 }} />
                  Gap 1: 跨步骤状态验证
                </h3>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                  <strong>症状</strong>：验证"开关状态变了"，但验证引擎无法引用前一步的元素状态。
                </p>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                  <strong>根因</strong>：传统 verify 只能验证"当前页面有什么"
                  （absolute assertion），无法验证"相对于之前，什么变了"
                  （relative assertion）。verify 引擎是
                  <strong>无状态</strong>的，每一次验证都从空白开始，看不到前一步的快照。
                </p>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 8 }}>
                  <strong>影响场景</strong>：
                </p>
                <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20, marginBottom: 12 }}>
                  <li><code>Toggle switch in [QA] container</code> 后验证开关状态从 off → on</li>
                  <li><code>Fill &apos;price&apos; input</code> 后验证价格从 $10 → $15</li>
                  <li><code>Click &apos;Submit&apos; button</code> 后验证按钮颜色从 blue → green</li>
                  <li><code>Select &apos;VIP&apos; option</code> 后验证下拉框值从 Standard → VIP</li>
                </ul>
                <p style={{ fontSize: 13, color: '#6b7280', lineHeight: 1.6, marginBottom: 0 }}>
                  <strong>关联</strong>：昨天实现的跨步骤内容验证
                  （{'{{step_7}}'} 变量引用）属于同一堵墙的"内容侧"
                  （验证表格里出现了某个值），今天实现的
                  <code>state_changed</code> + <code>ref_step</code> + <code>attribute</code>
                  属于"状态侧"（验证元素属性变了）。两者合起来才能完整覆盖跨步骤验证。
                </p>
              </div>

              {/* Gap 2 card */}
              <div className={styles.card}>
                <h3 style={{ color: '#d97706', marginBottom: 12, fontSize: 18, fontWeight: 600 }}>
                  <i className="fas fa-tag" style={{ marginRight: 8 }} />
                  Gap 2: 无标签控件定位
                </h3>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                  <strong>症状</strong>：<code>_locate_in_card</code> 硬编码
                  <code>if type == &quot;switch&quot;</code>，新增一种控件就要改代码。
                </p>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 8 }}>
                  <strong>根因</strong>：每加一个新 UI 模式（radio / icon button / slider 等），
                  都要改 <strong>4 个地方</strong>：
                </p>
                <table className={styles.guideTable} style={{ marginBottom: 12 }}>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>改动位置</th>
                      <th>改动内容</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td><code>page_template.py.tpl</code></td>
                      <td>加 <code>elif _target_type == &quot;xxx&quot;:</code> 分支</td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td><code>_ALL_HELPERS</code></td>
                      <td>注册新的 <code>_locate_xxx</code> helper 函数名</td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td>click 分支</td>
                      <td>路由到 <code>_locate_in_card</code></td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td>AST whitelist</td>
                      <td>允许模板渲染时调用该 helper</td>
                    </tr>
                  </tbody>
                </table>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 8 }}>
                  <strong>影响场景</strong>：
                </p>
                <ul style={{ fontSize: 13, color: '#333', lineHeight: 1.8, paddingLeft: 20, marginBottom: 12 }}>
                  <li>shadcn Switch（无 <code>aria-label</code>，只有 <code>role=&quot;switch&quot;</code>）</li>
                  <li>Radio group（<code>fieldset</code> + <code>legend</code>，控件自身无 label）</li>
                  <li>Icon button（只有 <code>SVG</code>，无文字）</li>
                  <li>Slider（<code>aria-valuenow</code> 但无 visible text）</li>
                  <li>Stepper（点击 wizard step）</li>
                </ul>
                <p style={{ fontSize: 13, color: '#6b7280', lineHeight: 1.6, marginBottom: 0 }}>
                  <strong>修复方向</strong>：dispatch table（<code>ELEMENT_SIGNATURES</code> dict）。
                  新增控件只需加一行
                  <code>&quot;radio&quot;: [&quot;button[role=&apos;radio&apos;]&quot;, &quot;button.peer.h-4.w-4&quot;]</code>，
                  所有 fallback / count / is_visible 逻辑自动复用。
                </p>
              </div>

              {/* Insight box: common essence */}
              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-lightbulb ${styles.insightIcon}`} style={{ color: '#0078d4' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>两堵墙的共同本质：语义鸿沟</div>
                  两堵墙的本质都是 <strong>"测试代码"与"被测页面"之间的语义鸿沟</strong>：
                  <br />
                  · Gap 1 打破"独立可验证"假设 —— 需要 <strong>状态快照</strong> 桥接前后两步
                  <br />
                  · Gap 2 打破"name 唯一确定"假设 —— 需要 <strong>容器锚点</strong> 桥接无 label 控件
                  <br />
                  <br />
                  两者的修复都是把<strong>隐式假设显式化</strong>：状态从内存变成 IntentHint 字段，
                  容器从隐式 DOM 结构变成 <code>container_anchor</code> 显式 JSON。
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB: V6/V7 ARCHITECTURE EVOLUTION (added 2026-07-20)
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'v6v7-evolution' && (
        <>
          {/* ─── Hero ─── */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-layer-group" /> V6 Stability + V7 Reuse + V8 Dedup
              </div>
              <h1>
                V6: 9 Surgical Cuts for Stability
                <br />
                V7: Three-Tier Cross-Project Reuse
                <br />
                V8: Cross-Project Template Dedup Roadmap
              </h1>
              <p className={styles.heroDesc}>
                V6 fixes &quot;fragile + slow&quot; via 9 independently-deployable
                phases (P0-P9). V7 builds on V6 foundations to enable cross-project
                reuse: new project onboarding drops from 100% self-written to
                80% shared + 20% project-specific, cutting debug cycles from 5-10
                to 1-3 per case. V8 reduces 58 unintentional duplicates via a
                6-cluster phased plan (P0-P4) while preserving intentional
                overrides marked with <code># OVERRIDDEN</code>.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-shield-halved" /> V6: Stability</span>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-recycle" /> V7: Reuse</span>
                <span className={`${styles.tag} ${styles.tagPurple}`}><i className="fas fa-filter" /> V8: Dedup</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-bug" /> Real-world Breakpoints B1-B9</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* Section 1: V6 9 Phases */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-shield-halved" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V6 — 9 Surgical Cuts for Stability</div>
                  <div className={styles.sectionSubtitle}>
                    Each phase independently deployable and rollback-safe
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    V6 does <strong>not</strong> introduce new architecture (V7 does).
                    Each phase is a surgical cut that fixes one specific pain point.
                    Phases are independently deployable, independently rollback-able,
                    and RunFromStart must NOT fail at any phase.
                  </p>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f0f5ff', borderBottom: '2px solid #0066ff' }}>
                        <th style={{ padding: 8, textAlign: 'left' }}>Phase</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Theme</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Key Contribution</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P0</strong></td>
                        <td style={{ padding: 8 }}>Integration Test Baseline</td>
                        <td style={{ padding: 8 }}>12-step centrifuge E2E baseline — without this, &quot;stability&quot; is unmeasurable</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P1</strong></td>
                        <td style={{ padding: 8 }}>IntentHint Schema Contract</td>
                        <td style={{ padding: 8 }}>Pydantic <code>extra=&quot;forbid&quot;</code> + C# mirror + delete ~20 schema-drift P-Fix patches. Kill &quot;yesterday passed, today failed&quot; drift.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P2</strong></td>
                        <td style={{ padding: 8 }}>post-step Side Effects → Task.Run</td>
                        <td style={{ padding: 8 }}>11 user-invisible DB writes async. Saves 3-6s/step. <strong>No new class</strong> (rejected BackgroundTaskQueue as over-engineering).</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P3</strong></td>
                        <td style={{ padding: 8 }}>Verify Path via Schema</td>
                        <td style={{ padding: 8 }}>Verify steps skip LLM routing, consume VerifyAssertion schema directly. 19-26s → ≤3s per verify step.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P4</strong></td>
                        <td style={{ padding: 8 }}>Remove Task.Delay(2000)</td>
                        <td style={{ padding: 8 }}>Delete 2s sleep on P1Verify gate retry. One-line fix, saves 2s/step on verify retry path.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P5</strong></td>
                        <td style={{ padding: 8 }}>TemplateHash Column</td>
                        <td style={{ padding: 8 }}>CapabilityLearned cache detects template changes. Kill &quot;developer A edits template, developer B&apos;s case fails&quot; interference. See breakpoint B8.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P6</strong></td>
                        <td style={{ padding: 8 }}>Template Cleanup</td>
                        <td style={{ padding: 8 }}>Delete 39 <code>print()</code> + 5 <code>logger.debug()</code> + 30 duplicate helper definitions. Fixed real BUG: <code>_modal_is_open</code> defined twice in same file.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P7</strong></td>
                        <td style={{ padding: 8 }}>Auto-Generated Helper Manifest</td>
                        <td style={{ padding: 8 }}><code>helper_manifest.json</code> auto-generated at MCP startup. Currently: 223 helpers, 62 duplicates, 4 dead code. Dev-time visibility — not runtime.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>P8</strong></td>
                        <td style={{ padding: 8 }}>Test Impact Mapping</td>
                        <td style={{ padding: 8 }}><code>test_impact_map.json</code>: helpers → templates → four_tuples → case_ids. Currently: 21 templates × 53 four_tuples. End of &quot;change blind&quot;.</td>
                      </tr>
                      <tr>
                        <td style={{ padding: 8 }}><strong>P9</strong></td>
                        <td style={{ padding: 8 }}>Helper Manifest Visualization</td>
                        <td style={{ padding: 8 }}>HelperManifest.tsx page (route <code>/helper-manifest</code>, Docs dropdown entry). Convert JSON from &quot;existing&quot; to &quot;usable&quot;.</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-lightbulb" style={{ color: '#0066ff' }} />
                  V6 Design Principles
                </div>
                <div className={styles.cardBody}>
                  <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
                    <li>
                      <strong>Defense-first</strong>: V6 introduces no new architecture. Surgical cuts only.
                    </li>
                    <li>
                      <strong>Reject over-engineering</strong>: C# mirror code (rejected — 80% internal logic changes give false confidence), BackgroundTaskQueue (rejected — no ordering requirement) all explicitly rejected with documented rationale.
                    </li>
                    <li>
                      <strong>Pain-point driven</strong>: every phase corresponds to a specific user pain quote.
                    </li>
                    <li>
                      <strong>Data + benchmark grounded</strong>: every phase has baseline + benchmark, no subjective &quot;is it faster&quot;.
                    </li>
                  </ul>
                </div>
              </div>
            </div>

            {/* Section 2: V7 Three-Tier Architecture */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-recycle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V7 — Three-Tier Cross-Project Reuse</div>
                  <div className={styles.sectionSubtitle}>
                    Built on V6 foundations. Separate OpenSpec required.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    <strong>Single sentence</strong>: New project onboarding drops from
                    &quot;100% self-written&quot; to &quot;80% shared + 20% project-specific&quot;,
                    cutting debug cycles from 5-10 to 1-3 per case.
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
{`Tier 1: Shared Library (NEW in V7)
  ├─ shared_actions/                (login, form_submit, table_filter, modal_confirm,
  │                                  menu_navigate, verify_common — semantic-level reuse)
  ├─ shared_ui_helpers.py.tpl       (canonical helpers, consolidated in V6 P6)
  ├─ shared_constants.yaml          (_FORCE_DISMISS_PATTERNS, _ICON_ALIASES, etc.)
  └─ shared_packs/                  (UI-library-specific bundles)
      ├─ ant_design_pack.yaml       (Ant Design selectors)
      ├─ element_plus_pack.yaml     (Element Plus selectors)
      ├─ shadcn_pack.yaml           (shadcn/ui selectors — centrifuge uses this)
      └─ native_pack.yaml           (native HTML selectors)

Tier 2: Project Layer (CURRENT — preserved, not broken)
  ├─ probe.yaml                    (project DOM probe)
  ├─ recording.gen.yaml            (project business recording)
  ├─ page_template.py.tpl          (project-specific action overrides ONLY)
  └─ CapabilityLearned (DB)        (project-specific sediment)

Tier 3: Runtime Layer (CURRENT — preserved)
  └─ L0 → L1 → L2 → ... → L8 fallback chain (V6 cleaned up, not redesigned)`}
                  </pre>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginTop: 12, marginBottom: 0 }}>
                    <strong>Composition rule</strong>:{' '}
                    <code>deep_merge(shared_pack &gt; shared_actions &gt; project_probe &gt; project_recording)</code>.
                    Shared library provides defaults. Project layer overrides project-specific behavior.
                  </p>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-link" style={{ color: '#0066ff' }} />
                  V7 Depends on V6 Phase Completion
                </div>
                <div className={styles.cardBody}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#f0f5ff', borderBottom: '2px solid #0066ff' }}>
                        <th style={{ padding: 8, textAlign: 'left' }}>V7 Capability</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>V6 Prerequisite</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}>shared_actions with strict shape</td>
                        <td style={{ padding: 8 }}>P1 IntentHint Schema Contract — without schema, shared IntentHint JSON drifts across projects</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}>shared_ui_helpers.py.tpl single canonical</td>
                        <td style={{ padding: 8 }}>P6 Template Cleanup — 13 duplicates consolidated to 1</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}>Cross-project change impact analysis</td>
                        <td style={{ padding: 8 }}>P7 Helper Manifest + P8 Test Impact Mapping — without these, shared changes = blind</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}>Team-facing knowledge panel</td>
                        <td style={{ padding: 8 }}>P9 Visualization Page — without UI, team can&apos;t browse shared library</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}>Safe FastPath invalidation on shared change</td>
                        <td style={{ padding: 8 }}>P5 TemplateHash — without hash, shared edit = stale cache = breakage</td>
                      </tr>
                      <tr>
                        <td style={{ padding: 8 }}>LockedScript double-lock stability</td>
                        <td style={{ padding: 8 }}>V6 stability baseline (P0-P9 all passing)</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-bullseye" style={{ color: '#0066ff' }} />
                  Why V7 is Separate (not merged into V6)
                </div>
                <div className={styles.cardBody}>
                  <ul style={{ paddingLeft: 20, lineHeight: 1.9 }}>
                    <li><strong>V6 is stability</strong>: V6 fixes &quot;fragile + slow&quot; via 9 surgical cuts. Mixing V7 scope risks destabilizing V6.</li>
                    <li><strong>V6 unblocks V7</strong>: P1 makes shared actions possible. P6 consolidates shared helpers. P7+P8 provide change impact analysis. P5 makes FastPath safe.</li>
                    <li><strong>V7 is architecture</strong>: V7 introduces new &quot;shared_actions&quot; layer. V6 explicitly avoids new architecture.</li>
                    <li><strong>Scope discipline</strong>: User&apos;s hard-won lesson — &quot;no OpenSpec, no review, no cutting.&quot; V7 needs its own OpenSpec review.</li>
                  </ul>
                  <p style={{ fontSize: 14, color: '#6b7280', lineHeight: 1.7, marginTop: 12, marginBottom: 0 }}>
                    <strong>Current status</strong>: V7 spec written to §10.9. <code>shared_actions/</code>{' '}
                    directory NOT created. <code>v7-OpenSpec.md</code> NOT started. Per user constraint:
                    &quot;cross-project reuse as a separate V7 phase.&quot;
                  </p>
                </div>
              </div>
            </div>

            {/* Section 3: Real-World Breakpoints (B1-B9) */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-bug" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Real-World Breakpoints (B1-B9)</div>
                  <div className={styles.sectionSubtitle}>
                    Production issues discovered during V6 execution — full details in Troubleshoot SOP page
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    V6 stability work uncovered 9 production breakpoints. Each breakpoint
                    is documented with: symptom, root cause, fix, and lesson learned.
                    See <strong>Troubleshoot SOP</strong> page → <strong>Known Breakpoints</strong> tab
                    for full details.
                  </p>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                    <thead>
                      <tr style={{ background: '#fff7e6', borderBottom: '2px solid #d48806' }}>
                        <th style={{ padding: 8, textAlign: 'left' }}>#</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Breakpoint</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Status</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Key Lesson</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B1</strong></td>
                        <td style={{ padding: 8 }}>CapabilityGap project field inconsistency</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>Log value ≠ stored value — verify in DB before claiming inconsistency</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B2</strong></td>
                        <td style={{ padding: 8 }}>strict mode retry bypasses HealRouter</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>All retry paths must go through HealRouter.Classify</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B3</strong></td>
                        <td style={{ padding: 8 }}>cascaded_failure does not trigger early-fail</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>FailFast strategy added to HealRouter</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B4</strong></td>
                        <td style={{ padding: 8 }}>AutoLockHealedStepsAsync is dead code</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>ClosedLoopService static cache + FinalizeAsync hook</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B5</strong></td>
                        <td style={{ padding: 8 }}>ClosedLoopService does not handle Recording status</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#d48806', fontWeight: 600 }}>PENDING</span></td>
                        <td style={{ padding: 8 }}>Closed-loop check must skip Recording state (= 5)</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B6</strong></td>
                        <td style={{ padding: 8 }}>L1VerdictEngine misclassifies Create button as MODAL_TRIGGER</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>has_modal_open parameter — but insufficient alone (see B7)</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B7</strong></td>
                        <td style={{ padding: 8 }}>radix-ui / shadcn-dialog modal detection failure</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}><strong>radix-ui Dialog lacks <code>aria-modal=true</code></strong> — original 3 selectors all missed it. Added 4 new selectors for radix-ui/shadcn/vaul.</td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B8</strong></td>
                        <td style={{ padding: 8 }}>CapabilityLearnedEntity missing TemplateHash column</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>V6 P5 — EF migration + backfill. Template changes invalidate FastPath cache safely.</td>
                      </tr>
                      <tr>
                        <td style={{ padding: 8 }}><strong>B9</strong></td>
                        <td style={{ padding: 8 }}>AutoJob slow SQL — SELECT * loading 1MB+ Base64</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>FIXED</span></td>
                        <td style={{ padding: 8 }}>Azure SQL 18s+ → &lt;500ms via <code>.Select()</code> projection. Lesson: never SELECT * on tables with blob columns.</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardTitle}>
                  <i className="fas fa-quote-left" style={{ color: '#0066ff' }} />
                  Cross-Reference
                </div>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 0 }}>
                    For full breakpoint details (symptom, investigation, fix code, lessons):
                    navigate to <strong>Docs → Troubleshoot SOP → Known Breakpoints</strong> tab.
                    Each breakpoint has a <code>Collapsible</code> with root cause analysis,
                    code snippets, and prevention guidance.
                  </p>
                </div>
              </div>
            </div>

            {/* Section 4: Where to See V7 in Action */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-eye" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Where to See V6/V7 in Action</div>
                  <div className={styles.sectionSubtitle}>
                    Three concrete entry points for the team
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
                    <li>
                      <strong>Helper Manifest visualization (V6 P9)</strong>:
                      Top nav <code>Docs → Helper Manifest</code> or URL{' '}
                      <code>/helper-manifest</code>. Browse 223 helpers, filter by
                      shared/overridden/orphan, see related cases per helper.
                    </li>
                    <li>
                      <strong>Helper Manifest JSON (V6 P7)</strong>:
                      <code>CN_Digital_AITesting_MCPPlaywrightCMP/helper_manifest.json</code> —
                      auto-generated on every MCP startup. Grep/jq for cross-template analysis.
                    </li>
                    <li>
                      <strong>Test Impact Map JSON (V6 P8)</strong>:
                      <code>CN_Digital_AITesting_MCPPlaywrightCMP/test_impact_map.json</code> —
                      auto-generated. Answers: &quot;if I change{' '}
                      <code>_click_with_spa_wait</code>, which cases should I regression-test?&quot;
                    </li>
                  </ol>
                </div>
              </div>
            </div>

            {/* Section 5: V8 P0 Closure Summary */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                  <i className="fas fa-filter" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>V8 P0 Closure Summary — Cross-Project Template Dedup</div>
                  <div className={styles.sectionSubtitle}>
                    Shipped 2026-07-14 · Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    V8 builds on V7&apos;s three-tier reuse foundation. V7 said{' '}
                    <em>&quot;you CAN override shared helpers&quot;</em>; V8 answers{' '}
                    <em>&quot;which overrides are INTENTIONAL vs which are accidental duplicates?&quot;</em>.
                    V8 only removes unintentional duplicates (no{' '}
                    <code># OVERRIDDEN</code> marker). Cross-project reuse stays a separate
                    future phase — V8 is dedup, not reuse.
                  </p>

                  {/* V7 Closure first */}
                  <div style={{ marginBottom: 16, padding: 12, background: '#f0fff4', borderRadius: 6, border: '1px solid #9ae6b4' }}>
                    <div style={{ fontWeight: 600, color: '#22543d', marginBottom: 6 }}>
                      <i className="fas fa-recycle" style={{ marginRight: 6 }} />
                      V7 Closure (shipped first — prerequisite for V8)
                    </div>
                    <p style={{ fontSize: 13, color: '#22543d', margin: 0, lineHeight: 1.6 }}>
                      FastPath failure now immediately soft-deletes the <code>CapabilityLearned</code> record.
                      Next run: fast-path query misses → LLM routing → <code>UpsertAsync</code> re-sediments
                      on success → fast-path hits again. Closed loop:{' '}
                      <code>delete → LLM → re-sediment → re-hit</code>. No more &quot;infinite retry on bad capability&quot;.
                    </p>
                  </div>

                  {/* V8 P0 deliverables */}
                  <div style={{ fontWeight: 600, marginBottom: 8 }}>
                    <i className="fas fa-check-circle" style={{ marginRight: 6, color: '#38a169' }} />
                    V8 P0 Deliverables (5 items — all shipped)
                  </div>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, marginBottom: 16 }}>
                    <thead>
                      <tr style={{ background: '#faf5ff', borderBottom: '2px solid #805ad5' }}>
                        <th style={{ padding: 8, textAlign: 'left', width: 80 }}>Task</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Deliverable</th>
                        <th style={{ padding: 8, textAlign: 'left', width: 240 }}>Location</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>1.1</strong></td>
                        <td style={{ padding: 8 }}>
                          <code># OVERRIDDEN</code> marker convention documented in shared helpers header
                          (format + 5 valid reasons + 4 invalid reasons + scanner limitation).
                        </td>
                        <td style={{ padding: 8 }}>
                          <code>shared_ui_helpers.py.tpl</code> top docstring
                        </td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>1.2</strong></td>
                        <td style={{ padding: 8 }}>
                          Audited all 10 override sites: 4 true overrides rewritten with specific rationale,
                          6 duplicates left untouched (to be dedup&apos;d in P1-P3).
                        </td>
                        <td style={{ padding: 8 }}>
                          4 template files (centrifuge_pricing × 3 + oneforma × 1)
                        </td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>1.3</strong></td>
                        <td style={{ padding: 8 }}>
                          Manifest scanner recognizes <code>has_override=true</code> for 4 def-level helpers:
                          <code>_click_with_spa_wait</code>, <code>_modal_is_open</code>,{' '}
                          <code>_normalize_icon_name</code>, <code>_locate_input</code>.
                        </td>
                        <td style={{ padding: 8 }}>
                          <code>helper_manifest.py</code> scanner
                        </td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>1.5</strong></td>
                        <td style={{ padding: 8 }}>
                          Marker format validation tests (4 tests): rationale ≥ 10 chars, valid reason
                          keyword, within 5 lines of def, manifest flags known overrides. 98/98 PASS.
                        </td>
                        <td style={{ padding: 8 }}>
                          <code>tests/test_p7_helper_manifest.py</code> →{' '}
                          <code>TestV8OverriddenMarkerFormat</code>
                        </td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>2.1-2.4</strong></td>
                        <td style={{ padding: 8 }}>
                          Baseline manifest snapshot (223 helpers / 58 dups / 4 dead code) saved +
                          snapshot test skeleton (7 smoke tests PASS) ready for cluster-by-cluster
                          baseline assertions in P1-P3.
                        </td>
                        <td style={{ padding: 8 }}>
                          <code>tests/__snapshots__/v8-baseline-manifest.json</code> +{' '}
                          <code>tests/test_v8_snapshot_baseline.py</code>
                        </td>
                      </tr>
                      <tr>
                        <td style={{ padding: 8 }}><strong>3-4</strong></td>
                        <td style={{ padding: 8 }}>
                          Frontend knowledge transfer: V8DedupRoadmap panel (6 cluster cards + progress bar
                          + OVERRIDDEN convention collapsible) in HelperManifest page + 3 V8 cards
                          (V7 closure callout / OVERRIDDEN convention / 3 worked examples) in
                          NewProjectOnline page.
                        </td>
                        <td style={{ padding: 8 }}>
                          <code>HelperManifest/components/V8DedupRoadmap.tsx</code> +{' '}
                          <code>NewProjectOnline.tsx</code>
                        </td>
                      </tr>
                    </tbody>
                  </table>

                  {/* 6 cluster roadmap summary */}
                  <div style={{ fontWeight: 600, marginBottom: 8 }}>
                    <i className="fas fa-layer-group" style={{ marginRight: 6, color: '#805ad5' }} />
                    V8 6-Cluster Dedup Roadmap (P1 → P4)
                  </div>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, marginBottom: 16 }}>
                    <thead>
                      <tr style={{ background: '#faf5ff', borderBottom: '2px solid #805ad5' }}>
                        <th style={{ padding: 8, textAlign: 'left', width: 80 }}>Cluster</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Theme</th>
                        <th style={{ padding: 8, textAlign: 'left', width: 60 }}>Risk</th>
                        <th style={{ padding: 8, textAlign: 'left', width: 70 }}>Helpers</th>
                        <th style={{ padding: 8, textAlign: 'left', width: 60 }}>Phase</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>3</strong></td>
                        <td style={{ padding: 8 }}>Ant Design Date Picker (byte-identical expected)</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#38a169' }}>LOW</span></td>
                        <td style={{ padding: 8 }}>5</td>
                        <td style={{ padding: 8 }}><strong>P1</strong></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>5</strong></td>
                        <td style={{ padding: 8 }}>Modal Template (intune Fluent UI override)</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#38a169' }}>LOW</span></td>
                        <td style={{ padding: 8 }}>3</td>
                        <td style={{ padding: 8 }}><strong>P1</strong></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>4</strong></td>
                        <td style={{ padding: 8 }}>Table Template (5 table + 3 verify_engine)</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#3182ce' }}>LOW-MED</span></td>
                        <td style={{ padding: 8 }}>8</td>
                        <td style={{ padding: 8 }}><strong>P2</strong></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>1</strong></td>
                        <td style={{ padding: 8 }}>Page-Template Utilities (largest cluster)</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#38a169' }}>LOW</span></td>
                        <td style={{ padding: 8 }}>19</td>
                        <td style={{ padding: 8 }}><strong>P2</strong></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>6</strong></td>
                        <td style={{ padding: 8 }}>Cross-Cutting State (centrifuge_pricing OVERRIDDEN)</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#dd6b20' }}>MEDIUM</span></td>
                        <td style={{ padding: 8 }}>3</td>
                        <td style={{ padding: 8 }}><strong>P3</strong></td>
                      </tr>
                      <tr>
                        <td style={{ padding: 8 }}><strong>2</strong></td>
                        <td style={{ padding: 8 }}>Form-Template Ant Design (modal-aware logic)</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#dd6b20' }}>MEDIUM</span></td>
                        <td style={{ padding: 8 }}>14+</td>
                        <td style={{ padding: 8 }}><strong>P3</strong></td>
                      </tr>
                    </tbody>
                  </table>

                  {/* OVERRIDDEN convention brief */}
                  <div style={{ fontWeight: 600, marginBottom: 8 }}>
                    <i className="fas fa-code-branch" style={{ marginRight: 6, color: '#805ad5' }} />
                    <code># OVERRIDDEN</code> Marker Convention (brief)
                  </div>
                  <pre style={{ background: '#f5f5f5', padding: 12, borderRadius: 4, fontSize: 12, fontFamily: 'monospace', margin: '0 0 12px 0', overflowX: 'auto' }}>
{`# OVERRIDDEN[(scope-tag)]: <one-line rationale>
#
# [optional multi-line — MUST stay within 5 lines of def]
async def _click_with_spa_wait(locator, wait_navigation=False):
    ...`}
                  </pre>
                  <p style={{ fontSize: 13, color: '#4a5568', lineHeight: 1.6, marginBottom: 8 }}>
                    <strong>5 valid reasons</strong>: Framework difference · Behavioral difference ·
                    Domain-specific aliases · Different return shape · Different signature.
                    <br />
                    <strong>4 invalid reasons</strong> (must dedup): Forgot to dedup · Copy-pasted ·
                    Project-specific &quot;business logic&quot; but no code diff · Different logging only.
                  </p>
                  <div style={{ padding: 10, background: '#fffbea', borderRadius: 6, border: '1px solid #f6e05e', fontSize: 13, color: '#744210', lineHeight: 1.6 }}>
                    <i className="fas fa-exclamation-triangle" style={{ marginRight: 6 }} />
                    <strong>Scanner limitation:</strong> marker must be within 5 lines above a{' '}
                    <code>def</code>/<code>async def</code>. Dict/module-level constants (e.g.,{' '}
                    <code>_ICON_ALIASES</code>) are NOT tracked. Full OVERRIDDEN convention
                    detail + 3 decision worked examples (When to use Shared / Override / New)
                    live in <strong>Docs → New Project Onboarding → V8 cards</strong>.
                  </div>
                </div>
              </div>
            </div>

            {/* Section 6: How to track V8 progress */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-chart-line" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>How to Track V8 Progress</div>
                  <div className={styles.sectionSubtitle}>
                    Three live entry points — no manual reports
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <ol style={{ paddingLeft: 20, lineHeight: 1.9 }}>
                    <li>
                      <strong>V8DedupRoadmap panel (live progress)</strong>:
                      Top nav <code>Docs → Helper Manifest</code> or URL{' '}
                      <code>/helper-manifest</code>. Look for the purple-bordered panel{' '}
                      &quot;V8 Cross-Project Template Dedup Roadmap&quot; at the top. Shows:
                      progress bar <code>(baseline - current) / baseline</code> duplicate reduction,
                      4 stat cards, 6 cluster cards (with risk tag + helper count + project list),
                      and a collapsible OVERRIDDEN marker convention reference.
                    </li>
                    <li>
                      <strong>Baseline manifest snapshot (regression guard)</strong>:
                      <code>CN_Digital_AITesting_MCPPlaywrightCMP/tests/__snapshots__/v8-baseline-manifest.json</code>{' '}
                      — frozen at 223 helpers / 58 dups / 4 dead code (post-V7 closure baseline).
                      P1-P3 cluster tasks append per-helper signature snapshots to{' '}
                      <code>tests/test_v8_snapshot_baseline.py</code> to lock behavior.
                    </li>
                    <li>
                      <strong>Spec + tasks + checklist (authoritative scope)</strong>:
                      <code>.trae/specs/v8-cross-project-template-dedup/</code> directory contains
                      <code>spec.md</code> (architecture + 6 clusters + safety gates + worked examples),
                      <code>tasks.md</code> (11 tasks / ~90 subtasks), and{' '}
                      <code>checklist.md</code> (acceptance criteria, P0-P4).
                    </li>
                  </ol>
                </div>
              </div>
            </div>

            {/* Section: Pipeline Simplification — 3 Phase / 7 Stage + Runtime Census Probe */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-stream" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Pipeline Simplification — 3 Phase / 7 Stage + Runtime Census Probe</div>
                  <div className={styles.sectionSubtitle}>
                    18 stages → 7 stages · Spec: pipeline-execution-bugs-from-log-analysis §A5
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    The harness pipeline was simplified from <strong>18 incremental stages</strong> to
                    a <strong>3 Phase / 7 Stage</strong> model. Quality gates (semantic_finalize,
                    dna_handshake) are now <strong>INLINE post-conditions</strong> within their parent
                    stage, not standalone stages. A new <strong>Runtime Census Probe</strong> (Stage 2)
                    bridges static analysis and case generation by probing the live DOM.
                  </p>

                  <pre
                    style={{
                      background: '#0a1a2f',
                      color: '#7ee787',
                      padding: 16,
                      borderRadius: 6,
                      fontSize: 12,
                      lineHeight: 1.7,
                      overflow: 'auto',
                      margin: '0 0 16px',
                    }}
                  >{`Phase 1: Discovery
  Stage 1: source_probe        (static_probe + nav_menu_discoverer + element_registry)
  Stage 2: runtime_census  NEW (Playwright runtime DOM census, ~3 min)

Phase 2: Understanding
  Stage 3: semantic_builder    (intent_extractor + ast_rules + semantic_model)
  Stage 4: semantic_finalize   (quality gate, INLINE)

Phase 3: Generation
  Stage 5: case_generator      (DNA handshake INLINE + search_discoverer INLINE)
  Stage 6: validation          (dry_run + convergence_audit)
  Stage 7: import_postprocess  (case_importer + executor_extender + pre_sediment)`}</pre>

                  <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14, color: '#1a1f36' }}>
                    4-Layer Collaboration Model
                  </div>
                  <pre
                    style={{
                      background: '#f5f5f5',
                      padding: 12,
                      borderRadius: 4,
                      fontSize: 12,
                      lineHeight: 1.6,
                      overflow: 'auto',
                      margin: '0 0 12px',
                    }}
                  >{`Static Analysis (fe_probe)   → what elements EXIST in source        → element_registry
Runtime Census (Census)      → what elements are VISIBLE/enabled     → runtime_dom_inventory
Case Generation (Generator)  → fuse both to generate valid cases     → TestCaseEntity
MCP Execution (Orchestrator) → runtime adaptation + self-healing     → execution result`}</pre>

                  <p style={{ fontSize: 13, color: '#6b7280', lineHeight: 1.7, margin: 0 }}>
                    <strong>Runtime Census Probe</strong> is <strong>NOT case execution</strong>: no test
                    steps run, no MCP action_codegen, no OrchestratorEngine — only{' '}
                    <code>page.locator</code> + <code>isVisible()</code> DOM queries (~3 min for 30 pages).
                    It tells the case generator &quot;this element is runtime-invisible → don&apos;t
                    generate a case for it&quot; BEFORE any case is created, avoiding the expensive
                    &quot;generate → execute → fail → heal&quot; loop. Fallback: if backend/frontend is
                    not running → skip with WARNING → use static heuristic.
                  </p>
                </div>
              </div>
            </div>

            {/* Section: Quality Gate & Failure Fix Loop — No Silent Discard */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-shield-alt" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>
                    Quality Gate &amp; Failure Fix Loop — No Silent Discard
                  </div>
                  <div className={styles.sectionSubtitle}>
                    dry_run_audit + self_verify + A-E classification · No failed case is dropped silently
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.cardBody}>
                  <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 12 }}>
                    Every generated case passes through <strong>dry_run_audit</strong> +{' '}
                    <strong>self_verify</strong>. Failed cases are classified (<strong>A-E</strong>) and
                    routed to a fix loop — <strong>never silently discarded</strong>. Each class maps to
                    a specific fix layer and automation level, so the engineer knows exactly where to act.
                  </p>

                  <pre
                    style={{
                      background: '#0a1a2f',
                      color: '#7ee787',
                      padding: 16,
                      borderRadius: 6,
                      fontSize: 12,
                      lineHeight: 1.7,
                      overflow: 'auto',
                      margin: '0 0 16px',
                    }}
                  >{`LLM generates case
        │
        ▼
  dry_run_audit  +  self_verify
        │
        ├── PASS ──►  Library (TestCaseEntity)
        │
        └── FAIL ──►  A-E classify  ──►  fix loop  ──►  re-run  ──►  PASS / escalate`}</pre>

                  <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14, color: '#1a1f36' }}>
                    A-E Failure Routing Table
                  </div>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13, marginBottom: 16 }}>
                    <thead>
                      <tr style={{ background: '#e6f7e6', borderBottom: '2px solid #00a63e' }}>
                        <th style={{ padding: 8, textAlign: 'left' }}>Class</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Root Cause</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Fix Layer</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Automation</th>
                        <th style={{ padding: 8, textAlign: 'left' }}>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>A</strong></td>
                        <td style={{ padding: 8 }}>Case description</td>
                        <td style={{ padding: 8 }}><code>case_generator</code> (LLM regen)</td>
                        <td style={{ padding: 8 }}>Semi-auto</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>✅</span></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>B</strong></td>
                        <td style={{ padding: 8 }}>Semantic layer</td>
                        <td style={{ padding: 8 }}><code>intent_hints</code> / snapshot</td>
                        <td style={{ padding: 8 }}>Manual</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>✅</span></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>C</strong></td>
                        <td style={{ padding: 8 }}>Locator strategy</td>
                        <td style={{ padding: 8 }}><code>locator_strategies</code></td>
                        <td style={{ padding: 8 }}>Manual</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>✅</span></td>
                      </tr>
                      <tr style={{ borderBottom: '1px solid #eef2f6' }}>
                        <td style={{ padding: 8 }}><strong>D</strong></td>
                        <td style={{ padding: 8 }}>Variable system</td>
                        <td style={{ padding: 8 }}><code>BuiltinVariableManager</code></td>
                        <td style={{ padding: 8 }}>Auto</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>✅</span></td>
                      </tr>
                      <tr>
                        <td style={{ padding: 8 }}><strong>E</strong></td>
                        <td style={{ padding: 8 }}>Unknown</td>
                        <td style={{ padding: 8 }}>Review queue (human)</td>
                        <td style={{ padding: 8 }}>Manual</td>
                        <td style={{ padding: 8 }}><span style={{ color: '#00a63e', fontWeight: 600 }}>✅</span></td>
                      </tr>
                    </tbody>
                  </table>

                  <div
                    style={{
                      background: '#fff7e6',
                      border: '1px solid #d48806',
                      borderLeft: '4px solid #d48806',
                      borderRadius: 6,
                      padding: 12,
                      marginBottom: 16,
                      fontSize: 13,
                      color: '#1a1f36',
                      lineHeight: 1.7,
                    }}
                  >
                    <strong style={{ color: '#d48806' }}>⚠ Honesty note (no duplication):</strong>{' '}
                    CMP-side <code>unified_debug_console.json</code> is <strong>NOT built</strong> — backend{' '}
                    <code>FailureAnalysisBLL.BuildCausalChain</code> +{' '}
                    <code>BuildCopyForAiPrompt</code> provide equivalent via the View AI Analysis API
                    (<code>GET /TestCaseRunResult/GetAiSuggestion</code>). The fix loop here routes
                    failures by class; deep causal analysis is delegated to the existing backend service.
                    No duplication.
                  </div>

                  <div style={{ fontWeight: 600, marginBottom: 8, fontSize: 14, color: '#1a1f36' }}>
                    Output Artifacts
                  </div>
                  <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: '#4a5568', lineHeight: 1.9 }}>
                    <li>
                      <code>failure_classification_report.json</code> — per-case A-E class +{' '}
                      <code>fix_target</code>
                    </li>
                    <li>
                      <code>self_verify_report.json</code> — 4 typical cases (1 per template_type){' '}
                      API run result
                    </li>
                  </ul>
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      {/* ═══════════════════════════════════════════════════════════════════
       *  TAB: LLM FALLBACK CLASSIFIER RULES (added 2026-08-14)
       *  Based on spec: .trae/specs/llm-fallback-classifier-rule-resync/spec.md
       * ═══════════════════════════════════════════════════════════════════ */}
      {activeTab === 'llm-fallback' && (
        <>
          {/* ─── Hero ─── */}
          <div className={styles.hero}>
            <div className={styles.heroInner}>
              <div className={styles.heroBadge}>
                <i className="fas fa-robot" /> LLM Fallback Classifier
              </div>
              <h1>
                When LLM Fallback is Allowed (True)
                <br />
                vs Forbidden (False)
              </h1>
              <p className={styles.heroDesc}>
                The harness classifier inspects every step and decides whether
                IntentDirect + semantic layer can handle it alone (False), or
                whether LLM fallback is required (True). 8 scenarios trigger
                True; everything else stays False and runs deterministically.
                Even verify steps within these 8 scenarios go through LLM.
              </p>
              <div className={styles.heroMetaRow}>
                <span className={`${styles.tag} ${styles.tagGreen}`}><i className="fas fa-lock" /> False = Deterministic</span>
                <span className={`${styles.tag} ${styles.tagOrange}`}><i className="fas fa-robot" /> True = LLM Fallback</span>
                <span className={`${styles.tag} ${styles.tagBlue}`}><i className="fas fa-list-ol" /> 8 Scenarios</span>
              </div>
            </div>
          </div>

          <div className={styles.contentWrap}>
            {/* ─── Section 1: When LLM=True (8 scenarios) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-robot" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>When LLM Fallback = True (8 Scenarios)</div>
                  <div className={styles.sectionSubtitle}>
                    Harness marks <code>llm_fallback_eligible=true</code>. Runtime may invoke LLM
                    with strict schema + syntax validation.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  These 8 scenarios represent the limits of the current semantic layer
                  (templates + IntentDirect + snapshot yaml). They cannot be expressed
                  via static config alone, so LLM is allowed to step in with strong
                  guardrails (Few-shot examples, schema validation, syntax check,
                  one retry, then explicit failure).
                </p>

                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '5%' }}>#</th>
                      <th style={{ width: '14%' }}>Scenario</th>
                      <th style={{ width: '20%' }}>Trigger Condition</th>
                      <th style={{ width: '24%' }}>Typical Example</th>
                      <th style={{ width: '37%' }}>How LLM Handles It</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td><code>complex_verify</code> (free-text)</td>
                      <td>
                        Action contains <code>verify</code> + free-text keyword:
                        <code>looks</code> / <code>seems</code> /{' '}
                        <code>appears correct</code>
                      </td>
                      <td>&quot;Verify the dashboard looks correct&quot;</td>
                      <td>
                        <strong>Output:</strong> structured <code>Assertion</code> JSON
                        (type/operator/expected).<br />
                        <strong>Validate:</strong> Pydantic schema. Retry once on failure.<br />
                        <strong>Fail:</strong>{' '}
                        <code>llm_assertion_schema_violation</code>
                      </td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td><code>template_not_implemented</code></td>
                      <td>
                        Action is in <code>ActionLiteral</code> but the project
                        template has no <code>elif _action == &quot;xxx&quot;:</code> block
                      </td>
                      <td>&quot;Drag row to position X&quot; (no drag template)</td>
                      <td>
                        <strong>Output:</strong> Python script using project helpers
                        (<code>_click_with_spa_wait</code> etc).<br />
                        <strong>Constraint:</strong> no bare <code>page.click()</code>.<br />
                        <strong>Validate:</strong> <code>ast.parse()</code>. Retry once.<br />
                        <strong>Fail:</strong> <code>llm_script_syntax_error</code>
                      </td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td><code>unknown_target_type</code></td>
                      <td>
                        <code>target.type</code> not in <code>TargetTypeLiteral</code>
                        (33 known types). E.g. <code>tree</code>, <code>timeline</code>.
                      </td>
                      <td>&quot;Click node in the organization tree&quot;</td>
                      <td>
                        <strong>Output:</strong> Python script with CSS locator.<br />
                        <strong>Constraint:</strong> must call <code>audit_dom</code> first,
                        CSS selector only (no XPath).<br />
                        <strong>Fail:</strong>{' '}
                        <code>llm_locator_miss</code> when <code>count()==0</code> at runtime.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td><code>multi_target</code></td>
                      <td>
                        Action text matches <code>from ... to ...</code> pattern
                        (drag-and-drop, move between containers)
                      </td>
                      <td>&quot;Drag file from folder A to folder B&quot;</td>
                      <td>
                        <strong>Output:</strong> JSON with <code>source_locator</code> +{' '}
                        <code>target_locator</code> fields.<br />
                        <strong>Validate:</strong> <code>MultiTargetScript</code> schema.<br />
                        <strong>Note:</strong> Unstable — long-term fix is extending{' '}
                        <code>Target</code> schema with <code>secondary_target</code>.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>5</strong></td>
                      <td><code>iframe_context</code></td>
                      <td>
                        <code>target.context == &quot;iframe&quot;</code> OR action text
                        contains <code>iframe</code>
                      </td>
                      <td>&quot;Click Save button inside the embedded iframe&quot;</td>
                      <td>
                        <strong>Output:</strong> Python script using{' '}
                        <code>page.frame_locator(...)</code>.<br />
                        <strong>Constraint:</strong> no bare{' '}
                        <code>page.locator()</code> for iframe targets.<br />
                        <strong>Fail:</strong>{' '}
                        <code>llm_iframe_miss</code> when frame not found.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>6</strong></td>
                      <td><code>error_recovery</code></td>
                      <td>
                        Action contains <code>retry</code> / <code>wait</code> /{' '}
                        <code>recover</code> (inherently dynamic state)
                      </td>
                      <td>&quot;Retry clicking the button if popup appears&quot;</td>
                      <td>
                        <strong>Output:</strong> Python script wrapped in try/except.<br />
                        <strong>Constraint:</strong> 30s timeout cap.<br />
                        <strong>On exception:</strong> mark step{' '}
                        <code>warning</code> (not failed), case continues.<br />
                        <strong>Fail:</strong>{' '}
                        <code>llm_recovery_timeout</code> when timeout exceeded.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>7</strong></td>
                      <td><code>conditional_branch</code></td>
                      <td>
                        Action contains <code>&#32;if&#32;</code> /{' '}
                        <code>&#32;when&#32;</code> / <code>depending on</code> /{' '}
                        <code>in case</code>
                      </td>
                      <td>&quot;Click Save if error dialog appears&quot;</td>
                      <td>
                        <strong>Output:</strong> Python script with explicit{' '}
                        <code>if/else</code> block.<br />
                        <strong>Validate:</strong> <code>ast.parse()</code> must contain
                        an <code>If</code> node. Retry once.<br />
                        <strong>Fail:</strong>{' '}
                        <code>llm_conditional_syntax_error</code>
                      </td>
                    </tr>
                    <tr>
                      <td><strong>8</strong></td>
                      <td><code>runtime_variable_dependency</code></td>
                      <td>
                        <code>expected_value</code> or <code>value</code> contains{' '}
                        <code>{'{{...}}'}</code> placeholder referencing a runtime variable
                      </td>
                      <td>&quot;Verify value matches {'{{previous_step.output}}'}&quot;</td>
                      <td>
                        <strong>Output:</strong> Python script with <code>{'{{var}}'}</code> substitution.<br />
                        <strong>Validate:</strong> call{' '}
                        <code>VariableTraceBLL.GetVariableValue()</code> before execution.<br />
                        <strong>Fail:</strong>{' '}
                        <code>llm_variable_not_found</code> — LLM is never allowed to guess a value.
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxWarn}>
                <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Verify Steps Also Go Through LLM</div>
                  Even <code>verify</code> actions that fall into the 8 scenarios above
                  (e.g. &quot;Verify the value matches <code>{'{{previous_step.output}}'}</code>&quot;)
                  are processed by LLM — not by the static verify_runtime rule engine.
                  The 15-operator verify engine only handles cases where the assertion
                  can be expressed via <code>OperatorLiteral</code>. Anything requiring
                  LLM decomposition or runtime-variable resolution falls back to LLM.
                </div>
              </div>
            </div>

            {/* ─── Section 2: When LLM=False (default_static) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-lock" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>When LLM Fallback = False (Deterministic)</div>
                  <div className={styles.sectionSubtitle}>
                    Harness marks <code>llm_fallback_eligible=false</code>. Runtime uses
                    IntentDirect + semantic layer only. No LLM call.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  These scenarios are fully covered by the semantic layer (templates,
                  snapshot yaml, IntentDirect, IntentResolver DNA mechanism). They run
                  deterministically and reproducibly without any LLM call. This is the
                  default — the 9th rule <code>default_static</code>.
                </p>

                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '5%' }}>#</th>
                      <th style={{ width: '20%' }}>Scenario</th>
                      <th style={{ width: '24%' }}>Why It&apos;s Deterministic</th>
                      <th style={{ width: '26%' }}>Typical Example</th>
                      <th style={{ width: '25%' }}>How It&apos;s Handled</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td>Click / Fill / Select (known action with template)</td>
                      <td>
                        Action is in <code>ActionLiteral</code> AND project template
                        has the matching <code>elif _action == &quot;xxx&quot;:</code> block
                      </td>
                      <td>&quot;Click &apos;Save&apos; button&quot;</td>
                      <td>IntentDirect generates script from template + snapshot yaml</td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td>Hover (with template)</td>
                      <td>
                        <code>hover</code> action in <code>ActionLiteral</code> AND
                        project implements it (testing_coworker / ups / oneforma / flow)
                      </td>
                      <td>&quot;Hover over the tooltip&quot;</td>
                      <td>IntentDirect uses project&apos;s <code>_handle_hover</code> template</td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td>Menu navigation</td>
                      <td>
                        <code>IntentResolver</code> (DNA mechanism) injects{' '}
                        <code>resolved_url</code> / <code>resolved_menu_path</code> at runtime
                      </td>
                      <td>&quot;Click &apos;Test Suite&apos; menu item&quot;</td>
                      <td>
                        IntentResolver resolves label → URL via <code>nav_menu_config</code>.
                        No LLM needed (previously Rule 4 — removed in v2).
                      </td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td>Simple verify (single operator)</td>
                      <td>
                        Assertion can be expressed via one of the 15{' '}
                        <code>OperatorLiteral</code> values
                        (equals/contains/regex/between/at_least/at_most/etc)
                      </td>
                      <td>&quot;Verify the cell value equals 5&quot;</td>
                      <td>
                        <code>verify_runtime._compare()</code> /{' '}
                        <code>_compare_numeric()</code> handles it via static rule engine.
                        No LLM.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>5</strong></td>
                      <td>Verify with at_least / at_most / between</td>
                      <td>
                        New operators added in v2 spec (extends{' '}
                        <code>OperatorLiteral</code>). Replaces the old{' '}
                        <code>complex_verify</code> keyword matching.
                      </td>
                      <td>&quot;Verify the table contains at least 5 rows&quot;</td>
                      <td>
                        <code>_compare_numeric(actual, 5, &quot;at_least&quot;)</code> →{' '}
                        <code>actual &gt;= 5</code>. Deterministic.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>6</strong></td>
                      <td>Verify with contains_all / any_of</td>
                      <td>
                        Already in <code>OperatorLiteral</code>. Handles
                        &quot;all of A, B, C&quot; / &quot;any of X, Y&quot; patterns.
                      </td>
                      <td>&quot;Verify the row contains all of: A, B, C&quot;</td>
                      <td>
                        <code>_compare(actual, &quot;A,B,C&quot;, &quot;contains_all&quot;)</code>.
                        Deterministic.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>7</strong></td>
                      <td>Known target_type (33 types)</td>
                      <td>
                        <code>target.type</code> is in <code>TargetTypeLiteral</code>{' '}
                        (link/button/input/dropdown/checkbox/...)
                      </td>
                      <td>&quot;Click &apos;Submit&apos; button&quot; (target_type=button)</td>
                      <td>
                        Project template has matching locator strategy (button →{' '}
                        <code>_locate_page_button</code>).
                      </td>
                    </tr>
                    <tr>
                      <td><strong>8</strong></td>
                      <td>Linear actions (no if/when/retry)</td>
                      <td>
                        Action text contains no conditional keywords and no
                        <code>from ... to ...</code> pattern
                      </td>
                      <td>&quot;Fill the Username field with &apos;admin&apos;&quot;</td>
                      <td>
                        IntentDirect generates linear script. No branching.
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#52c41a' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Default = False (Deterministic)</div>
                  If none of the 8 True scenarios match, the classifier returns{' '}
                  <code>(False, &quot;default_static&quot;)</code>. This is the safe default —
                  the step runs via IntentDirect + semantic layer, with zero LLM calls
                  and 100% reproducibility.
                </div>
              </div>
            </div>

            {/* ─── Section 3: Stability Guardrails ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                  <i className="fas fa-shield-halved" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Stability Guardrails (When LLM=True)</div>
                  <div className={styles.sectionSubtitle}>
                    LLM is probabilistic. 6 guardrails constrain it to deterministic behavior.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '5%' }}>#</th>
                      <th style={{ width: '22%' }}>Guardrail</th>
                      <th style={{ width: '38%' }}>What It Does</th>
                      <th style={{ width: '35%' }}>Why It Matters</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td><strong>Prompt Template per Scenario</strong></td>
                      <td>
                        8 templates in <code>config/prompts/llm_fallback/&lt;scenario&gt;.txt</code>.
                        Each has scenario-specific instructions, no free-form prompting.
                      </td>
                      <td>
                        Eliminates prompt drift. Same scenario → same prompt → same output shape.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td><strong>Few-shot Examples</strong></td>
                      <td>
                        Each prompt embeds 2-3 correct examples showing the expected
                        output structure (JSON or Python script).
                      </td>
                      <td>
                        Anchors LLM output format. Reduces hallucination.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td><strong>Schema Validation</strong></td>
                      <td>
                        For JSON outputs (complex_verify / multi_target): validate against
                        Pydantic schema (<code>Assertion</code> / <code>MultiTargetScript</code>).
                      </td>
                      <td>
                        Catches malformed LLM output before it reaches runtime.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td><strong>Syntax Validation</strong></td>
                      <td>
                        For script outputs: <code>ast.parse()</code> must succeed. For{' '}
                        <code>conditional_branch</code>: AST must contain an <code>If</code> node.
                      </td>
                      <td>
                        Catches Python syntax errors before execution.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>5</strong></td>
                      <td><strong>Retry Once, Then Fail</strong></td>
                      <td>
                        On validation failure: retry the LLM call once. If retry also fails,
                        mark the step <code>failed</code> with an explicit reason (e.g.{' '}
                        <code>llm_assertion_schema_violation</code>).
                      </td>
                      <td>
                        No silent pass. No infinite retry. Explicit failure → diagnostic loop.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>6</strong></td>
                      <td><strong>CapabilityGap Reporting</strong></td>
                      <td>
                        Every LLM fallback invocation (success or failure) writes a row to
                        the <code>CapabilityGap</code> table with the scenario name and reason.
                      </td>
                      <td>
                        Feeds back into the next harness run — semantic layer gaps get
                        prioritized for template / schema extension.
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Stability Matrix per Scenario</div>
                  <strong>Stable</strong>: #1 complex_verify, #6 error_recovery, #8 runtime_var —
                  strong schema/timeout constraints.<br />
                  <strong>Conditionally stable</strong>: #2 template_not_implemented, #3
                  unknown_target_type, #5 iframe, #7 conditional_branch — depend on
                  Few-shot + syntax check.<br />
                  <strong>Unstable</strong>: #4 multi_target — schema limitation, long-term
                  fix is <code>Target.secondary_target</code> field.
                </div>
              </div>
            </div>

            {/* ─── Section 3.5: Existing Lock Mechanism (复用，不新造) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                  <i className="fas fa-recycle" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Lock Mechanism — Reused, Not Reinvented</div>
                  <div className={styles.sectionSubtitle}>
                    LLM fallback scripts reuse the existing platform lock mechanism
                    (CapabilityLearned + AutoLock + FastPath). No new lock table needed.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  When an LLM fallback script passes execution + L1Verify strict mode,
                  it is automatically sedimented to the existing{' '}
                  <code>CapabilityLearned</code> table via{' '}
                  <code>ClosedLoopService.RecordHealedStep()</code>. The next run of the
                  same step signature hits <code>FastPath</code> directly — no LLM call
                  needed. This is the same mechanism that locks IntentDirect scripts.
                </p>

                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '5%' }}>#</th>
                      <th style={{ width: '25%' }}>Mechanism Component</th>
                      <th style={{ width: '40%' }}>What It Does</th>
                      <th style={{ width: '30%' }}>Code Location</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td><code>RecordHealedStep(runGuid, stepNo)</code></td>
                      <td>
                        LLM fallback script passes → register stepNo for sediment.
                        Called at <code>OrchestratorStepExecutor.cs L4194</code>.
                      </td>
                      <td><code>ClosedLoopService.cs</code></td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td><code>AutoLockHealedStepsAsync</code></td>
                      <td>
                        Case ends → <code>FinalizeAsync</code> calls AutoLock → script
                        sedimented to <code>CapabilityLearned</code> table
                        (Source=execution).
                      </td>
                      <td><code>CapabilityLearnedBLL.cs</code></td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td><code>CapabilityLearned</code> table</td>
                      <td>
                        Stores locked scripts. Unique key:
                        Project+Context+Action+TargetType+SelectorHash.
                        Confidence starts at 0.7, increases on success, drops to
                        stale (&lt;0.3) on failure.
                      </td>
                      <td><code>CapabilityLearnedEntity.cs</code></td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td><code>FastPath</code> query</td>
                      <td>
                        Next run: FastPath queries <code>CapabilityLearned</code> →
                        if hit: uses locked script, skips LLM call entirely.
                        Log: <code>[FastPath] HIT</code>.
                      </td>
                      <td><code>OrchestratorStepExecutor.cs L1200</code></td>
                    </tr>
                    <tr>
                      <td><strong>5</strong></td>
                      <td><code>TemplateHash</code> invalidation</td>
                      <td>
                        When MCP template changes, TemplateHash changes → old locks
                        become MISS → fall through to LLM → re-sediment with new hash.
                      </td>
                      <td><code>CapabilityLearnedEntity.cs TemplateHash field</code></td>
                    </tr>
                    <tr>
                      <td><strong>6</strong></td>
                      <td><code>DegradeAsync</code> / <code>DeleteAsync</code></td>
                      <td>
                        Locked script fails execution → Confidence -= 0.3. If
                        &lt; 0.3 → Status=stale → no longer used by FastPath.
                      </td>
                      <td><code>CapabilityLearnedBLL.cs L247-L270</code></td>
                    </tr>
                    <tr>
                      <td><strong>7</strong></td>
                      <td><code>_ACTION_BLACKLIST</code> bypass (Task 8)</td>
                      <td>
                        <code>Source=execution</code> (LLM fallback) bypasses the
                        blacklist (scroll/wait/navigate/hover/blur/focus).<br />
                        <strong>Principle</strong>: lock is a runtime capability —
                        harness only classifies; AutoLock must not reject LLM
                        fallback scripts based on action name.
                      </td>
                      <td><code>CapabilityLearnedBLL.cs L106-L112</code></td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#52c41a' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Why No New Lock Table Needed</div>
                  The existing <code>CapabilityLearned</code> + <code>AutoLock</code> +
                  <code>FastPath</code> mechanism is already wired into the LLM fallback
                  path (since Task 1.5 of <code>restore-llm-fallback-with-throttling-and-incremental-harness</code>).
                  LLM scripts and IntentDirect scripts share the same lock table —
                  both go through <code>RecordHealedStep</code> →{' '}
                  <code>AutoLockHealedStepsAsync</code> → <code>FastPath</code> reuse.
                  <strong> No new <code>LLMScriptLock</code> entity needed.</strong>
                </div>
              </div>
            </div>

            {/* ─── Section 4: Rule Priority Order ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                  <i className="fas fa-list-ol" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Rule Priority Order (First Match Wins)</div>
                  <div className={styles.sectionSubtitle}>
                    Classifier evaluates rules in this order. First match returns; later
                    rules are not checked.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '10%' }}>Priority</th>
                      <th style={{ width: '22%' }}>Rule</th>
                      <th style={{ width: '18%' }}>Reason Label</th>
                      <th style={{ width: '15%' }}>Eligible</th>
                      <th style={{ width: '35%' }}>Example</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr><td>1</td><td>complex_verify</td><td><code>complex_verify</code></td><td>True</td><td>&quot;Verify the dashboard looks correct&quot;</td></tr>
                    <tr><td>2</td><td>template_not_implemented</td><td><code>template_not_implemented</code></td><td>True</td><td>&quot;Drag row to position X&quot; (no drag template)</td></tr>
                    <tr><td>3</td><td>unknown_target_type</td><td><code>unknown_target_type</code></td><td>True</td><td>target_type=<code>tree</code> (not in 33 known types)</td></tr>
                    <tr><td>4</td><td>multi_target</td><td><code>multi_target</code></td><td>True</td><td>&quot;Drag file from A to B&quot;</td></tr>
                    <tr><td>5</td><td>iframe_context</td><td><code>iframe_context</code></td><td>True</td><td>target.context=<code>iframe</code></td></tr>
                    <tr><td>6</td><td>error_recovery</td><td><code>error_recovery</code></td><td>True</td><td>&quot;Retry clicking if popup appears&quot;</td></tr>
                    <tr><td>7</td><td>conditional_branch</td><td><code>conditional_branch</code></td><td>True</td><td>&quot;Click Save if error dialog appears&quot;</td></tr>
                    <tr><td>8</td><td>runtime_variable_dependency</td><td><code>runtime_variable_dependency</code></td><td>True</td><td>expected=<code>{'{{previous_step.output}}'}</code></td></tr>
                    <tr><td>9</td><td>default_static (fallback)</td><td><code>default_static</code></td><td>False</td><td>&quot;Click &apos;Save&apos; button&quot; (known action, template exists)</td></tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxDanger}>
                <i className={`fas fa-times-circle ${styles.insightIcon}`} style={{ color: '#f5222d' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Removed in v2: Rule 4 menu_not_in_config</div>
                  Previously menu navigation triggered LLM fallback when the label
                  wasn&apos;t in <code>nav_menu_config</code>. This is now handled by
                  <code>IntentResolver</code> (DNA mechanism) at runtime, which injects{' '}
                  <code>resolved_url</code> / <code>resolved_menu_path</code>. No LLM
                  needed for menu navigation.
                </div>
              </div>
            </div>

            {/* ─── Section 5: Scenario Coverage Check (主动构造) ─── */}
            <div className={styles.section}>
              <div className={styles.sectionHeader}>
                <div className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                  <i className="fas fa-shield-heart" />
                </div>
                <div>
                  <div className={styles.sectionTitle}>Scenario Coverage Check — Proactive Test Generation</div>
                  <div className={styles.sectionSubtitle}>
                    Harness doesn&apos;t wait for users to write these scenarios.
                    It proactively synthesizes test cases for all 8 scenarios as a system health check.
                  </div>
                </div>
              </div>

              <div className={styles.card}>
                <div className={styles.insightBox + ' ' + styles.insightBoxWarn} style={{ marginBottom: 20 }}>
                  <i className={`fas fa-exclamation-triangle ${styles.insightIcon}`} style={{ color: '#d48806' }} />
                  <div className={styles.insightContent}>
                    <div className={styles.insightTitle}>Why Proactive Generation Matters</div>
                    If we only detect scenarios reactively (when a user writes a case
                    that hits one), we discover gaps in production — too late. The harness
                    proactively generates one CoverageCheck case per scenario per project,
                    runs them, and verifies each scenario has a working handling path
                    (IntentDirect OR LLM Fallback). Failures surface during harness, not
                    during production runs.
                  </div>
                </div>

                <p style={{ fontSize: 14, color: '#4a5568', lineHeight: 1.7, marginBottom: 16 }}>
                  After <code>case_generator</code> stage, the harness scans all generated
                  cases for the current project and checks whether each of the 8 scenarios
                  is represented. Missing scenarios trigger{' '}
                  <code>ScenarioCoverageGenerator</code> to synthesize one test case per
                  missing scenario, using the project&apos;s real pages.
                </p>

                <table className={styles.guideTable}>
                  <thead>
                    <tr>
                      <th style={{ width: '5%' }}>#</th>
                      <th style={{ width: '20%' }}>Scenario</th>
                      <th style={{ width: '38%' }}>Synthesis Strategy</th>
                      <th style={{ width: '37%' }}>Expected Outcome</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td><strong>1</strong></td>
                      <td><code>complex_verify</code></td>
                      <td>
                        Generate a verify step: &quot;Verify the dashboard looks correct&quot;
                        (uses <code>looks</code> keyword — free-text verify)
                      </td>
                      <td>
                        LLM decomposes into structured <code>Assertion</code> JSON.
                        Case passes if schema validation succeeds.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>2</strong></td>
                      <td><code>template_not_implemented</code></td>
                      <td>
                        Generate a step using an action verb the project template
                        does NOT implement (e.g., <code>drag</code> if no{' '}
                        <code>elif _action == &quot;drag&quot;:</code> block)
                      </td>
                      <td>
                        LLM generates ad-hoc script using project helpers.
                        Case passes if <code>ast.parse()</code> succeeds and script runs.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>3</strong></td>
                      <td><code>unknown_target_type</code></td>
                      <td>
                        Generate a step targeting a <code>tree</code> /{' '}
                        <code>timeline</code> / <code>breadcrumb</code> element
                        (not in <code>TargetTypeLiteral</code> 33 types)
                      </td>
                      <td>
                        LLM inspects DOM via <code>audit_dom</code> and generates CSS locator.
                        Case passes if locator <code>count()&gt;0</code>.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>4</strong></td>
                      <td><code>multi_target</code></td>
                      <td>
                        Generate a step: &quot;Drag item from list A to list B&quot;
                        (<code>from ... to ...</code> pattern)
                      </td>
                      <td>
                        LLM generates <code>MultiTargetScript</code> JSON.
                        Case passes if schema validation succeeds.
                        <strong> Unstable</strong> — long-term fix is{' '}
                        <code>Target.secondary_target</code> schema.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>5</strong></td>
                      <td><code>iframe_context</code></td>
                      <td>
                        Generate a step with <code>target.context = &quot;iframe&quot;</code>
                        (if the project has iframe pages) OR skip with{' '}
                        <code>reason: no_iframe_in_project</code>
                      </td>
                      <td>
                        LLM generates script using <code>page.frame_locator()</code>.
                        Case passes if frame is found.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>6</strong></td>
                      <td><code>error_recovery</code></td>
                      <td>
                        Generate a step: &quot;Retry clicking the button if popup appears&quot;
                        (uses <code>retry</code> / <code>wait</code> / <code>recover</code> keyword)
                      </td>
                      <td>
                        LLM generates try/except wrapped script with 30s timeout.
                        Case passes if script executes without timeout.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>7</strong></td>
                      <td><code>conditional_branch</code></td>
                      <td>
                        Generate a step: &quot;Click Save if error dialog appears&quot;
                        (uses <code> if </code> / <code> when </code> /{' '}
                        <code>depending on</code> / <code>in case</code>)
                      </td>
                      <td>
                        LLM generates script with <code>if/else</code> block.
                        Case passes if <code>ast.parse()</code> contains an <code>If</code> node.
                      </td>
                    </tr>
                    <tr>
                      <td><strong>8</strong></td>
                      <td><code>runtime_variable_dependency</code></td>
                      <td>
                        Generate a step with{' '}
                        <code>expected_value = {'{{previous_step.output}}'}</code> placeholder
                      </td>
                      <td>
                        LLM generates script with <code>{'{{var}}'}</code> substitution.
                        Case passes if variable exists in <code>VariableTraceBLL</code>.
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxInfo}>
                <i className={`fas fa-info-circle ${styles.insightIcon}`} style={{ color: '#1890ff' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>CoverageCheck Case Rules</div>
                  <ul style={{ margin: '8px 0 0 20px', padding: 0, fontSize: 14, lineHeight: 1.8 }}>
                    <li>Case type: <code>CoverageCheck = 99</code></li>
                    <li>Tags: <code>scenario_coverage_case=true</code>, <code>scenario_type=&lt;name&gt;</code></li>
                    <li>Name format: <code>[CoverageCheck] &lt;scenario&gt; for &lt;project&gt;</code></li>
                    <li>Skip standardize LLM call (pre-built IntentHint)</li>
                    <li><strong>MUST pass or fail with explicit scenario reason</strong> — silent pass is NOT allowed</li>
                    <li>Silent pass detection: <code>coverage_check_silent_pass</code> failure reason</li>
                    <li>Failures recorded in <code>CapabilityGap</code> table → feed back to next harness run</li>
                  </ul>
                </div>
              </div>

              <div className={styles.insightBox + ' ' + styles.insightBoxSuccess}>
                <i className={`fas fa-check-circle ${styles.insightIcon}`} style={{ color: '#52c41a' }} />
                <div className={styles.insightContent}>
                  <div className={styles.insightTitle}>Coverage Report Output</div>
                  After harness completes, <code>scenario_coverage_report.json</code> is
                  generated per project with:
                  <code>{'{"all_covered": true/false, "covered": [...], "missing": [...], "synthesized_cases": [...], "last_check_time": "..."}}'}</code>.
                  When <code>all_covered=true</code>, the system has verified handling
                  paths for all 8 scenarios for that project.
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

export default HowItWorks;
