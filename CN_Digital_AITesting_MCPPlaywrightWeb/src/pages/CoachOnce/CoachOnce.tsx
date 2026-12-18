import { useState } from 'react';
import { Card, Tag, Timeline, Typography, Collapse, Space, Alert, Tabs, Table } from 'antd';
import {
  BookOutlined,
  RocketOutlined,
  SafetyCertificateOutlined,
  ApartmentOutlined,
  DatabaseOutlined,
  BgColorsOutlined,
  CodeOutlined,
  CheckSquareOutlined,
  BulbOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  CheckCircleTwoTone,
  FileTextOutlined,
  BlockOutlined,
  ExperimentOutlined,
  BugOutlined,
  SyncOutlined,
  AppstoreOutlined,
  DashboardOutlined,
  BuildOutlined,
} from '@ant-design/icons';
import styles from '../McpGuide/index.module.less';

const { Title, Paragraph, Text } = Typography;

/* ============================================================
 * CoachOnce.tsx — Stepwise Sedimentation Doc Engineering Guide
 *
 * Audience: Documentation engineers, frontend developers, tech leads
 * Goal: After reading this page, anyone can convert the
 *       stepwise-sedimentation spec into a high-quality visual
 *       HTML document.
 *
 * Language: English (all headings, body, diagram labels)
 * Structure: 8 chapters organized in Tabs + Collapse for details
 * ============================================================ */

// ─── ASCII Diagram constants (ALL ENGLISH) ─────────────────────────

// Chapter 2 — One-glance overview: 4 things + 2 tables + 3 defense lines
const SUMMARY_DIAGRAM = `┌──────────────────────────────────────────────────────────────────────────┐
│           STEPWISE SEDIMENTATION — ONE-GLANCE OVERVIEW                    │
│                                                                           │
│  ┌─── 4 THINGS PER RECORDED STEP ────────────────────────────────┐       │
│  │  1. Gap Discovery       → CapabilityGap table (open)           │       │
│  │  2. Semantic Snapshot   → recording.gen.yaml (selector)        │       │
│  │  3. Capability Learning → CapabilityLearned table (active)     │       │
│  │  4. Template Snippet    → CapabilityLearned.TemplateSnippet    │       │
│  └────────────────────────────────────────────────────────────────┘       │
│                                                                           │
│  ┌─── 2 TABLES ────────────────────────────────────────────────┐         │
│  │  CapabilityGap     = "What I CANNOT do"  (open → fixed)     │         │
│  │  CapabilityLearned = "What I LEARNED"    (active → stronger) │         │
│  └──────────────────────────────────────────────────────────────┘         │
│                                                                           │
│  ┌─── 3 DEFENSE LINES ────────────────────────────────────────┐          │
│  │  Line 1: Deadlock  → async queue (on_step_recorded)         │          │
│  │  Line 2: I/O       → memory buffer + timed flush            │          │
│  │  Line 3: Duplicate → unique key + query-before-write        │          │
│  └──────────────────────────────────────────────────────────────┘         │
│                                                                           │
│  FLOW: Record → Discover Gaps → Sediment Capabilities → Get Smarter      │
└───────────────────────────────────────────────────────────────────────────┘`;

// Chapter 3 — 3-layer shield model
const DEFENSE_LINES_DIAGRAM = `┌──────────────────────────────────────────────────────────────────────┐
│                    3 DEFENSE LINES — SHIELD MODEL                     │
│                                                                       │
│          ┌───────────────────────────────────────────┐               │
│          │  LINE 3: Duplicate Write (innermost)      │               │
│          │  Unique Key: Project+Context+Action+      │               │
│          │             TargetType+SelectorHash       │               │
│          │  DB unique index + query-before-write     │               │
│          └───────────────────┬───────────────────────┘               │
│                              │                                        │
│          ┌───────────────────┴───────────────────────┐               │
│          │  LINE 2: I/O (middle)                     │               │
│          │  Memory buffer + timed flush              │               │
│          │  Threshold: 3s OR 5 items → flush to disk │               │
│          └───────────────────┬───────────────────────┘               │
│                              │                                        │
│          ┌───────────────────┴───────────────────────┐               │
│          │  LINE 1: Deadlock (outermost)             │               │
│          │  async queue: on_step_recorded → put()    │               │
│          │  worker task handles heavy I/O + DB calls │               │
│          └───────────────────────────────────────────┘               │
│                                                                       │
│  THREAT → [Deadlock shield] → [I/O shield] → [Duplicate shield] → DB │
└───────────────────────────────────────────────────────────────────────┘`;

// Chapter 4 — End-to-end flowchart of the 4 things
const FOUR_THINGS_FLOWCHART = `┌──────────────────────────────────────────────────────────────────────┐
│              THE 4 THINGS PER RECORDED STEP — FLOWCHART               │
│                                                                       │
│  User Action (click / fill / navigate)                                │
│       │                                                               │
│       ▼                                                               │
│  JS Listener (page.expose_function + CDP, CSP-safe)                   │
│       │                                                               │
│       ▼                                                               │
│  on_step_recorded(features)  ← only queue.put(), returns immediately  │
│       │                                                               │
│       ▼                                                               │
│  ┌─── async queue ────────────────────────────────────────────┐      │
│  │  worker task pops features → _process_step(features)       │      │
│  └───────────────────────────┬───────────────────────────────────┘      │
│                              │                                        │
│  ┌───────────────────────────┴──────────────────────────────────┐     │
│  │  Step A: NLConverter.convert_single_step → IntentHint        │     │
│  │  (rule engine → template match → LLM async fallback)         │     │
│  └───────────────────────────┬──────────────────────────────────┘     │
│                              │                                        │
│         ┌────────────────────┼────────────────────┐                   │
│         ▼                    ▼                    ▼                   │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────┐             │
│  │ 1 Gap Probe  │   │ 2 YAML Write │   │ 3 Learned    │             │
│  │ query builder│   │ append       │   │ write (only  │             │
│  │ + snapshot   │   │ selector to  │   │ if no gap)   │             │
│  │ → Gap table  │   │ recording.   │   │ → Learned    │             │
│  │   (if miss)  │   │ gen.yaml     │   │   table      │             │
│  │              │   │ via buffer   │   │ + unique key │             │
│  └──────────────┘   └──────────────┘   └──────────────┘             │
│         │                                                │            │
│         │           4 Template Snippet (P1, optional)    │            │
│         └──────► generate suggestion ────────────────────┘            │
│                                                                       │
│  RESULT: Gap table + recording.gen.yaml + Learned table updated       │
└───────────────────────────────────────────────────────────────────────┘`;

// Chapter 5 — ER diagram of the two tables
const GAP_LEARNED_ER_DIAGRAM = `┌──────────────────────────────────────────────────────────────────────┐
│       TWO TABLES — ER DIAGRAM (CapabilityGap vs CapabilityLearned)    │
│                                                                       │
│  ┌─── CapabilityGap ────────┐       ┌─── CapabilityLearned ──────┐   │
│  │  "What I CANNOT do"      │       │  "What I LEARNED"          │   │
│  │                           │       │                             │   │
│  │  Id          (PK)         │       │  Id            (PK)         │   │
│  │  Project                  │  1:1  │  Project                    │   │
│  │  Context     ─────────────┼───────┼─► Context                   │   │
│  │  Action      ─────────────┼───────┼─► Action                    │   │
│  │  TargetType  ─────────────┼───────┼─► TargetType                │   │
│  │  GapType                  │       │  Selector                   │   │
│  │  ErrorPattern             │       │  SelectorHash (unique idx)  │   │
│  │  IntentSnippet            │       │  IntentHintJson             │   │
│  │  DomSummary               │       │  ElementFeatures            │   │
│  │  Status     (open/closed) │       │  TemplateSnippet            │   │
│  │  FailedScript             │       │  Confidence   (0.0 - 1.0)   │   │
│  │                           │       │  Source (recording/probe/   │   │
│  │                           │       │         manual/execution)   │   │
│  │  Written: exec fail +     │       │  HitCount                   │   │
│  │          recording        │       │  LastUsedAt                 │   │
│  │  Read:   HealRouter / dev │       │  Status (active / stale)    │   │
│  │                           │       │                             │   │
│  │                           │       │  Written: recording + exec  │   │
│  │                           │       │  Read:   execution fast-path│   │
│  └───────────────────────────┘       └─────────────────────────────┘   │
│                                                                       │
│  LIFECYCLE:                                                          │
│    Gap(open) → dev fixes → Learned(active, conf=0.7)                  │
│    → exec pass → Confidence up (0.7→0.85→1.0)                        │
│    → exec fail → Confidence down (0.7→0.4)                           │
│    → if Confidence < 0.3 → Status=stale + reopen Gap                 │
└───────────────────────────────────────────────────────────────────────┘`;

// Chapter 6 — HTML page layout mockup
const HTML_STRUCTURE_DIAGRAM = `┌──────────────────────────────────────────────────────────────────────┐
│              HTML PAGE STRUCTURE — LAYOUT MOCKUP                      │
│                                                                       │
│  ┌─── Page Container (max-width 1200px, centered) ──────────────┐   │
│  │                                                               │   │
│  │  ┌─── Hero Card ─────────────────────────────────────────┐   │   │
│  │  │  Badge | Title | Subtitle | Description               │   │   │
│  │  │  [tag] [tag] [tag] [tag]                              │   │   │
│  │  └───────────────────────────────────────────────────────┘   │   │
│  │                                                               │   │
│  │  ┌─── Tabs (type="card", 8 horizontal tabs) ─────────────┐   │   │
│  │  │  [1.Purpose] [2.Summary] [3.Defense] [4.Things] ...   │   │   │
│  │  └───────────────────────────┬───────────────────────────┘   │   │
│  │                              │                               │   │
│  │  ┌───────────────────────────┴───────────────────────────┐   │   │
│  │  │  Active Tab Content                                    │   │   │
│  │  │                                                         │   │   │
│  │  │  ┌── Card ───────────────────────────────────────┐    │   │   │
│  │  │  │  Title + Icon                               │    │   │   │
│  │  │  │  Paragraph (intro)                          │    │   │   │
│  │  │  │  <pre> ASCII Diagram </pre>                 │    │   │   │
│  │  │  │  Alert (callout: red/yellow/green)          │    │   │   │
│  │  │  └─────────────────────────────────────────────┘    │   │   │
│  │  │                                                         │   │   │
│  │  │  ┌── Collapse (default collapsed) ──────────────┐    │   │   │
│  │  │  │  > Technical Details (click to expand)       │    │   │   │
│  │  │  │    → Code snippets, field definitions        │    │   │   │
│  │  │  └─────────────────────────────────────────────┘    │   │   │
│  │  │                                                         │   │   │
│  │  │  ┌── Table (field comparison) ─────────────────┐    │   │   │
│  │  │  │  Field | Type | Description                  │    │   │   │
│  │  │  └─────────────────────────────────────────────┘    │   │   │
│  │  └─────────────────────────────────────────────────────┘   │   │
│  └───────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────┘`;

// Chapter 7 — Cookbook preview of reusable patterns
const COOKBOOK_PREVIEW = `┌──────────────────────────────────────────────────────────────────────┐
│         COMPONENT & DIAGRAM COOKBOOK — REUSABLE PATTERNS              │
│                                                                       │
│  PATTERN 1: Card + Typography.Title for chapter headers               │
│  ┌──────────────────────────────────────────────────────────┐        │
│  │  <Card>                                                  │        │
│  │    <Title level={4}><Icon /> Chapter Title</Title>       │        │
│  │    <Paragraph type="secondary">Intro text...</Paragraph>  │        │
│  │    <pre className={styles.codeBlock}>{DIAGRAM}</pre>      │        │
│  │  </Card>                                                 │        │
│  └──────────────────────────────────────────────────────────┘        │
│                                                                       │
│  PATTERN 2: Tabs for multi-section navigation                         │
│  ┌──────────────────────────────────────────────────────────┐        │
│  │  <Tabs type="card" items={[                              │        │
│  │    { key: '1', label: <span><Icon /> Title</span>,       │        │
│  │      children: <Content /> },                             │        │
│  │    ...                                                    │        │
│  │  ]} />                                                    │        │
│  └──────────────────────────────────────────────────────────┘        │
│                                                                       │
│  PATTERN 3: Collapse for technical details                            │
│  ┌──────────────────────────────────────────────────────────┐        │
│  │  <Collapse items={[                                       │        │
│  │    { key: '1', label: 'Technical Details',               │        │
│  │      children: <Code /> },                                │        │
│  │  ]} />                                                    │        │
│  └──────────────────────────────────────────────────────────┘        │
│                                                                       │
│  PATTERN 4: Alert for defense line callouts                           │
│  ┌──────────────────────────────────────────────────────────┐        │
│  │  <Alert type="error"   message="Line 1: Deadlock" />     │        │
│  │  <Alert type="warning" message="Line 2: I/O Buffer" />   │        │
│  │  <Alert type="success" message="Line 3: Unique Key" />   │        │
│  └──────────────────────────────────────────────────────────┘        │
│                                                                       │
│  ASCII DIAGRAM TEMPLATE (see code snippet below for full example):    │
│    1. Define a const with a template literal (backtick string)        │
│    2. Use box-drawing characters for borders and arrows               │
│    3. Render inside <pre> with monospace font + overflow-x: auto      │
└───────────────────────────────────────────────────────────────────────┘`;

// ─── Data: 3 defense lines ──────────────────────────────────────────
const DEFENSE_LINES_DATA = [
  {
    key: '1',
    line: 'Line 1 — Deadlock Prevention',
    threat: 'Recording UI freezes if JS listener blocks on I/O',
    mechanism: 'asyncio.Queue + worker task',
    detail: 'on_step_recorded() only calls queue.put(); a dedicated worker task handles NL conversion, DB writes, and YAML flush',
    alertType: 'error',
  },
  {
    key: '2',
    line: 'Line 2 — I/O Throttling',
    threat: 'Writing recording.gen.yaml on every step causes disk thrash',
    mechanism: 'Memory buffer + timed flush (3s or 5 items)',
    detail: 'Selectors accumulate in a dict; a background timer flushes to disk when 3 seconds elapse OR 5 items are buffered',
    alertType: 'warning',
  },
  {
    key: '3',
    line: 'Line 3 — Duplicate Write Guard',
    threat: 'User clicks the same button 5 times; 5 duplicate rows inserted',
    mechanism: 'Unique Key + query-before-write',
    detail: 'Key = Project+Context+Action+TargetType+SelectorHash(md5[:8]); query first, update if exists, insert if not; DB unique index as backstop',
    alertType: 'success',
  },
];

// ─── Data: 4 things per step ────────────────────────────────────────
const FOUR_THINGS_DATA = [
  {
    key: '1',
    thing: 'Gap Discovery',
    target: 'CapabilityGap table',
    condition: 'No builder in _ACTION_BUILDERS OR no selector in semantic_snapshot',
    action: 'Write Gap record (GapType=3 RecordingDiscovered)',
    priority: 'P0',
  },
  {
    key: '2',
    thing: 'Semantic Snapshot',
    target: 'recording.gen.yaml',
    condition: 'Always (extract selector from recorded element)',
    action: 'Incremental append to semantic_snapshot via I/O buffer',
    priority: 'P0',
  },
  {
    key: '3',
    thing: 'Capability Learning',
    target: 'CapabilityLearned table',
    condition: 'No gap found (builder + selector exist)',
    action: 'Write IntentHint + selector + element features (Confidence=0.7)',
    priority: 'P0',
  },
  {
    key: '4',
    thing: 'Template Snippet',
    target: 'CapabilityLearned.TemplateSnippet',
    condition: 'New action type discovered (no builder)',
    action: 'Generate template fragment suggestion for developer reference',
    priority: 'P1 (optional)',
  },
];

// ─── Data: CapabilityGap fields ─────────────────────────────────────
const GAP_TABLE_FIELDS = [
  { key: '1', field: 'Id', type: 'long (PK)', desc: 'Auto-increment primary key' },
  { key: '2', field: 'Project', type: 'string', desc: 'oneforma / flow / ups' },
  { key: '3', field: 'Context', type: 'string', desc: 'form / table / page / modal' },
  { key: '4', field: 'Action', type: 'string', desc: 'fill / click / select / navigate' },
  { key: '5', field: 'TargetType', type: 'string', desc: 'input / button / checkbox / menu_item' },
  { key: '6', field: 'GapType', type: 'int', desc: '1=NoBuilder, 2=BuilderFailure, 3=RecordingDiscovered' },
  { key: '7', field: 'ErrorPattern', type: 'string', desc: 'NoBuilder_RecordingDiscovered / MissingSemanticSnapshot' },
  { key: '8', field: 'IntentSnippet', type: 'string', desc: 'IntentHint JSON (truncated to 256 chars)' },
  { key: '9', field: 'DomSummary', type: 'string', desc: 'DOM summary of the failed/recorded element' },
  { key: '10', field: 'Status', type: 'string', desc: 'open / closed' },
  { key: '11', field: 'FailedScript', type: 'string', desc: 'Script that failed (execution-time gaps only)' },
];

// ─── Data: CapabilityLearned fields ─────────────────────────────────
const LEARNED_TABLE_FIELDS = [
  { key: '1', field: 'Id', type: 'long (PK)', desc: 'Auto-increment primary key' },
  { key: '2', field: 'Project', type: 'string', desc: 'oneforma / flow / ups' },
  { key: '3', field: 'Context', type: 'string', desc: 'form / table / page / modal' },
  { key: '4', field: 'Action', type: 'string', desc: 'fill / click / select / navigate' },
  { key: '5', field: 'TargetType', type: 'string', desc: 'input / button / checkbox / menu_item' },
  { key: '6', field: 'Selector', type: 'string', desc: 'Actual CSS selector (e.g. .el-button.login-btn)' },
  { key: '7', field: 'SelectorHash', type: 'string', desc: 'md5(selector)[:8] — for unique index' },
  { key: '8', field: 'IntentHintJson', type: 'string', desc: 'Full IntentHint JSON with semantic_locator' },
  { key: '9', field: 'ElementFeatures', type: 'string', desc: 'Element features JSON (tag/id/class/text/aria-label)' },
  { key: '10', field: 'TemplateSnippet', type: 'string', desc: 'Generated template fragment suggestion (P1)' },
  { key: '11', field: 'Confidence', type: 'decimal', desc: '0.7 (recording) → 1.0 (exec pass x3) → 0.4 (exec fail)' },
  { key: '12', field: 'Source', type: 'string', desc: 'recording / probe / manual / execution' },
  { key: '13', field: 'HitCount', type: 'int', desc: 'Times hit by execution fast-path' },
  { key: '14', field: 'LastUsedAt', type: 'DateTime?', desc: 'Last time used by fast-path' },
  { key: '15', field: 'Status', type: 'string', desc: 'active / stale (stale if Confidence < 0.3)' },
];

// ─── Data: Conversion checklist ─────────────────────────────────────
const CHECKLIST_ITEMS = [
  { key: '1', item: 'All 8 chapters present with ASCII diagrams', gate: 'Structure' },
  { key: '2', item: 'Every technical term has a plain-English explanation', gate: 'Readability' },
  { key: '3', item: 'Defense lines have red/yellow/green callout alerts', gate: 'Visual' },
  { key: '4', item: 'Two-table relationship has an ER diagram', gate: 'Architecture' },
  { key: '5', item: '4-things flow has an end-to-end flowchart', gate: 'Completeness' },
  { key: '6', item: 'npm run build passes (no JSX expression ambiguity)', gate: 'Build' },
  { key: '7', item: 'Page renders without white screen', gate: 'Runtime' },
  { key: '8', item: 'English throughout (no mixed language)', gate: 'Language' },
  { key: '9', item: 'Tabs used for 8-chapter navigation', gate: 'Structure' },
  { key: '10', item: 'Collapse used for technical details (code/field defs)', gate: 'Structure' },
  { key: '11', item: 'Table used for field definitions and comparisons', gate: 'Visual' },
  { key: '12', item: 'Timeline used for step-by-step flows', gate: 'Visual' },
];

// ─── Data: Cookbook patterns ────────────────────────────────────────
const COOKBOOK_PATTERNS = [
  {
    key: '1',
    pattern: 'Card + Typography.Title',
    use: 'Chapter headers and framed content blocks',
    antComponent: '<Card><Title level={4}>...</Title></Card>',
  },
  {
    key: '2',
    pattern: 'Tabs (type="card")',
    use: 'Multi-chapter horizontal navigation',
    antComponent: '<Tabs type="card" items={[...]} />',
  },
  {
    key: '3',
    pattern: 'Collapse',
    use: 'Collapsible technical details (code, field defs)',
    antComponent: '<Collapse items={[{key, label, children}]} />',
  },
  {
    key: '4',
    pattern: 'Table',
    use: 'Field definitions, comparison tables, RACI matrices',
    antComponent: '<Table dataSource={...} columns={...} />',
  },
  {
    key: '5',
    pattern: 'Timeline',
    use: 'Step-by-step flows, lifecycle sequences',
    antComponent: '<Timeline items={[{color, children}]} />',
  },
  {
    key: '6',
    pattern: 'Alert',
    use: 'Defense line callouts (error/warning/success)',
    antComponent: '<Alert type="error" message="..." />',
  },
  {
    key: '7',
    pattern: 'Tag',
    use: 'Labels for priority, status, role',
    antComponent: '<Tag color="green">P0</Tag>',
  },
  {
    key: '8',
    pattern: 'pre + codeBlock style',
    use: 'ASCII art diagrams (monospace, overflow-x auto)',
    antComponent: '<pre className={styles.codeBlock}>{DIAGRAM}</pre>',
  },
];

// ─── Tab type ───────────────────────────────────────────────────────
type TabKey =
  | 'purpose'
  | 'summary'
  | 'defense'
  | 'four-things'
  | 'tables'
  | 'html'
  | 'cookbook'
  | 'checklist'
  | 'v6-v7';

// ─── Component ──────────────────────────────────────────────────────
export default function CoachOnce() {
  const [activeTab, setActiveTab] = useState<TabKey>('purpose');

  return (
    <div className={styles.guidePage}>
      {/* ─── Hero ─── */}
      <div className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>
            <i className="fas fa-book" /> Doc Engineering Guide
          </div>
          <h1>Coach Once</h1>
          <p className={styles.heroDesc}>
            A self-contained guide for converting the Stepwise Sedimentation spec into a
            high-quality visual HTML document. Audience: documentation engineers, frontend
            developers, and tech leads. After reading this page, anyone can render the spec
            as a polished, diagram-rich web page.
          </p>
        </div>
      </div>

      {/* ─── Tabs (8 chapters) ─── */}
      <div className={styles.contentWrap}>
        <Tabs
          activeKey={activeTab}
          onChange={(k) => setActiveTab(k as TabKey)}
          type="card"
          size="large"
          items={[
            // ─── Chapter 1: Purpose & Audience ───────────────────────
            {
              key: 'purpose',
              label: (<span><BookOutlined /> 1. Purpose</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <BookOutlined style={{ color: '#0066ff' }} /> Purpose & Audience
                    </Title>
                    <Paragraph>
                      This document guides you through converting the{' '}
                      <Text strong>Stepwise Sedimentation spec</Text> into a visual HTML
                      document. It is the companion to <Text code>HowItWorks.tsx</Text>,
                      but with a different focus:
                    </Paragraph>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={[
                        { key: '1', doc: 'HowItWorks.tsx', focus: 'How to DO stepwise sedimentation (business logic)', audience: 'PM / BA', language: 'Chinese' },
                        { key: '2', doc: 'CoachOnce.tsx', focus: 'How to RENDER it as an HTML document (doc engineering)', audience: 'Doc engineers / Devs', language: 'English' },
                      ]}
                      columns={[
                        { title: 'Document', dataIndex: 'doc', key: 'doc',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Focus', dataIndex: 'focus', key: 'focus' },
                        { title: 'Audience', dataIndex: 'audience', key: 'audience' },
                        { title: 'Language', dataIndex: 'language', key: 'language' },
                      ]}
                    />
                  </Card>

                  <Card title={<span><TeamOutlined /> Who Should Read This</span>}>
                    <Space direction="vertical" size="small">
                      <Paragraph>
                        <Text strong>Documentation engineers</Text> — responsible for
                        maintaining the spec as a living HTML document.
                      </Paragraph>
                      <Paragraph>
                        <Text strong>Frontend developers</Text> — implementing the page,
                        adding new chapters, or extending existing diagrams.
                      </Paragraph>
                      <Paragraph>
                        <Text strong>Tech leads</Text> — reviewing the spec-to-HTML
                        conversion for completeness and accuracy.
                      </Paragraph>
                    </Space>
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Prerequisite"
                      description="Read the stepwise-sedimentation spec.md first (especially sections 3.5 and 7). This guide assumes familiarity with the core concepts: 4 things, 2 tables, 3 defense lines."
                    />
                  </Card>

                  <Card title={<span><BulbOutlined /> What You Will Learn</span>}>
                    <Timeline
                      items={[
                        { color: 'blue', children: 'How to structure 8 chapters using Ant Design Tabs' },
                        { color: 'blue', children: 'How to render ASCII art diagrams in <pre> blocks with proper styling' },
                        { color: 'blue', children: 'How to use Collapse for collapsible technical details' },
                        { color: 'blue', children: 'How to use Table for field definitions and comparisons' },
                        { color: 'blue', children: 'How to use Alert for defense line callouts (red/yellow/green)' },
                        { color: 'blue', children: 'How to avoid JSX expression ambiguity (e.g. curly braces in text)' },
                      ]}
                    />
                  </Card>
                </Space>
              ),
            },

            // ─── Chapter 2: Design Summary in 5 Minutes ──────────────
            {
              key: 'summary',
              label: (<span><RocketOutlined /> 2. Summary</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <RocketOutlined style={{ color: '#0066ff' }} /> Design Summary in 5 Minutes
                    </Title>
                    <Paragraph type="secondary">
                      The core concept in one sentence: <Text strong>Record once,
                      discover gaps proactively, sediment capabilities, and the system
                      gets smarter every time</Text>. Here is the one-glance overview.
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{SUMMARY_DIAGRAM}</pre>
                  </Card>

                  <Card title={<span><ApartmentOutlined /> The 4 Things</span>}>
                    <Paragraph type="secondary">
                      Every recorded step triggers 4 actions in sequence. Each action
                      writes to a different target.
                    </Paragraph>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={FOUR_THINGS_DATA}
                      columns={[
                        { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                        { title: 'Thing', dataIndex: 'thing', key: 'thing',
                          render: (v: string) => <Tag color="blue">{v}</Tag> },
                        { title: 'Target', dataIndex: 'target', key: 'target',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Condition', dataIndex: 'condition', key: 'condition' },
                        { title: 'Action', dataIndex: 'action', key: 'action' },
                        { title: 'Priority', dataIndex: 'priority', key: 'priority', align: 'center' as const,
                          render: (v: string) => v.startsWith('P0') ? <Tag color="red">{v}</Tag> : <Tag color="orange">{v}</Tag> },
                      ]}
                    />
                  </Card>

                  <Card title={<span><DatabaseOutlined /> The 2 Tables</span>}>
                    <Paragraph type="secondary">
                      Two tables form a closed loop: <Text strong>Gap</Text> records what
                      the system cannot do; <Text strong>Learned</Text> records what it has
                      learned. Gaps get fixed and become Learned; Learned records get
                      validated or degraded.
                    </Paragraph>
                    <Alert
                      type="info"
                      showIcon
                      message="The closed loop"
                      description={(
                        <span>
                          <Text strong>Gap (open)</Text> → developer fixes →{' '}
                          <Text strong>Learned (active, Confidence=0.7)</Text> → execution
                          validates → Confidence up (pass) or down (fail) → if{' '}
                          <Text code>{'< 0.3'}</Text> → Status=stale + reopen Gap.
                        </span>
                      )}
                    />
                  </Card>
                </Space>
              ),
            },

            // ─── Chapter 3: The 3 Defense Lines ───────────────────────
            {
              key: 'defense',
              label: (<span><SafetyCertificateOutlined /> 3. Defense</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <SafetyCertificateOutlined style={{ color: '#f5222d' }} /> The 3 Defense Lines
                    </Title>
                    <Paragraph type="secondary">
                      Three layers of protection shield the recording pipeline from
                      deadlocks, I/O thrash, and duplicate writes. Each line addresses a
                      specific threat identified during expert review.
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{DEFENSE_LINES_DIAGRAM}</pre>
                  </Card>

                  <Card title={<span><ThunderboltOutlined /> Defense Lines Detail</span>}>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={DEFENSE_LINES_DATA}
                      columns={[
                        { title: 'Line', dataIndex: 'line', key: 'line',
                          render: (v: string) => <Text strong>{v}</Text> },
                        { title: 'Threat', dataIndex: 'threat', key: 'threat' },
                        { title: 'Mechanism', dataIndex: 'mechanism', key: 'mechanism',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Detail', dataIndex: 'detail', key: 'detail' },
                      ]}
                    />
                  </Card>

                  {DEFENSE_LINES_DATA.map((d) => (
                    <Alert
                      key={d.key}
                      type={d.alertType as 'error' | 'warning' | 'success'}
                      showIcon
                      message={d.line}
                      description={(
                        <span>
                          <Text strong>Threat:</Text> {d.threat}
                          <br />
                          <Text strong>Mechanism:</Text> <Text code>{d.mechanism}</Text>
                          <br />
                          <Text strong>Detail:</Text> {d.detail}
                        </span>
                      )}
                    />
                  ))}

                  <Card title={<span><CodeOutlined /> Defense Line 1 — Async Queue Code</span>}>
                    <Paragraph type="secondary">
                      The key constraint: <Text code>on_step_recorded()</Text> only calls{' '}
                      <Text code>queue.put()</Text> and returns immediately. A dedicated
                      worker task handles all heavy operations.
                    </Paragraph>
                    <Collapse
                      items={[
                        {
                          key: '1',
                          label: 'Python implementation (sedimentation_service.py)',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`class RecordingSedimentationService:
    def __init__(self, nl_converter, yaml_writer, gap_probe, learned_writer):
        self._step_queue = asyncio.Queue()
        self._worker_task = None
        self._nl_converter = nl_converter
        self._yaml_writer = yaml_writer
        self._gap_probe = gap_probe
        self._learned_writer = learned_writer

    async def on_step_recorded(self, features: dict):
        """JS callback entry: only enqueue, return immediately (deadlock guard)"""
        await self._step_queue.put(features)

    async def _queue_worker(self):
        """Independent worker: handles all heavy work"""
        while True:
            features = await self._step_queue.get()
            if features is None:
                break
            try:
                await self._process_step(features)
            except Exception as e:
                logger.warning(f"[Sedimentation] step failed: {e}")`}</pre>
                          ),
                        },
                      ]}
                    />
                  </Card>

                  <Card title={<span><CodeOutlined /> Defense Line 3 — Unique Key Code</span>}>
                    <Paragraph type="secondary">
                      The unique key is <Text code>Project+Context+Action+TargetType+SelectorHash</Text>.
                      SelectorHash is <Text code>md5(selector)[:8]</Text>. Query before write;
                      DB unique index as backstop.
                    </Paragraph>
                    <Collapse
                      items={[
                        {
                          key: '1',
                          label: 'Python implementation (capability_learned_writer.py)',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`async def write_learned(self, intent_hint, features, project):
    selector = features.get('selector', '')
    # Defense Line 3: unique key + query-before-write
    selector_hash = hashlib.md5(selector.encode()).hexdigest()[:8]
    existing = await self._query_by_key(
        project, intent_hint['context'], intent_hint['action'],
        intent_hint['target_type'], selector_hash)
    if existing:
        # Already exists: update LastUsedAt, do NOT duplicate insert
        await self._update_existing(existing['id'], features)
        return
    # Insert new record
    payload = {
        "Project": project,
        "SelectorHash": selector_hash,  # for DB unique index
        "Confidence": 0.7,
        "Source": "recording",
        ...
    }
    await self._http_post_async("/api/capabilitylearned/upsert", payload)`}</pre>
                          ),
                        },
                      ]}
                    />
                  </Card>
                </Space>
              ),
            },

            // ─── Chapter 4: The 4 Things per Step ─────────────────────
            {
              key: 'four-things',
              label: (<span><ApartmentOutlined /> 4. Four Things</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <ApartmentOutlined style={{ color: '#0066ff' }} /> The 4 Things per Step
                    </Title>
                    <Paragraph type="secondary">
                      When a user records an action (click, fill, navigate), the system does
                      4 things in sequence. The flowchart below shows the end-to-end pipeline
                      from browser event to database write.
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{FOUR_THINGS_FLOWCHART}</pre>
                  </Card>

                  <Card title={<span><BlockOutlined /> Step-by-Step Breakdown</span>}>
                    <Timeline
                      items={[
                        { color: 'blue', children: 'User performs an action in the browser (click / fill / navigate)' },
                        { color: 'blue', children: 'JS listener (via page.expose_function + CDP, CSP-safe) captures 20+ element features' },
                        { color: 'blue', children: 'on_step_recorded(features) enqueues to asyncio.Queue — returns immediately (Defense Line 1)' },
                        { color: 'green', children: 'Worker task pops features → NLConverter.convert_single_step → IntentHint (rule engine → template → LLM fallback)' },
                        { color: 'orange', children: 'Thing 1: Gap Probe — query _ACTION_BUILDERS + semantic_snapshot → if missing, write CapabilityGap (GapType=3)' },
                        { color: 'orange', children: 'Thing 2: Semantic Snapshot — extract selector → append to recording.gen.yaml via I/O buffer (Defense Line 2)' },
                        { color: 'green', children: 'Thing 3: Capability Learning — if no gap, write CapabilityLearned (Confidence=0.7, Source=recording) with unique key (Defense Line 3)' },
                        { color: 'purple', children: 'Thing 4 (P1): Template Snippet — if new action type, generate template fragment suggestion' },
                      ]}
                    />
                  </Card>

                  <Card title={<span><BulbOutlined /> Key Constraint: No Gap = Write Learned</span>}>
                    <Alert
                      type="info"
                      showIcon
                      message="Why Thing 3 only runs if no gap"
                      description={(
                        <span>
                          If a gap is found (Thing 1), the capability is incomplete — there
                          is no builder or no selector. Writing to CapabilityLearned would
                          record an incomplete capability. Instead, the gap is recorded and
                          the developer fixes it. Once fixed (builder added + selector
                          verified), the next recording will find no gap and write to
                          CapabilityLearned. This ensures only complete, validated
                          capabilities enter the Learned table.
                        </span>
                      )}
                    />
                  </Card>

                  <Card title={<span><CodeOutlined /> CapabilityProbeService</span>}>
                    <Paragraph type="secondary">
                      The probe service queries <Text code>_ACTION_BUILDERS</Text> (Python
                      dict) and <Text code>get_semantic_snapshot()</Text> (config_loader).
                      Both are in-memory operations — no cross-service calls.
                    </Paragraph>
                    <Collapse
                      items={[
                        {
                          key: '1',
                          label: 'Python implementation (capability_probe_service.py)',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`async def probe_and_record(self, intent_hint, features, project) -> bool:
    """Returns True if a gap was found"""
    context = intent_hint.get('context', 'page')
    action = intent_hint.get('action', 'click')
    target_type = intent_hint.get('target_type', '')
    gap_found = False

    # 1. Check _ACTION_BUILDERS
    builder = get_action_builder(context, action)
    if builder is None:
        await self._record_gap(project, context, action, target_type,
            intent_hint, features, gap_type=3,
            error_pattern="NoBuilder_RecordingDiscovered")
        gap_found = True

    # 2. Check semantic_snapshot
    snapshot = get_semantic_snapshot(project)
    ctx_block = snapshot.get(context, {})
    if not ctx_block:
        await self._record_gap(project, context, action, target_type,
            intent_hint, features, gap_type=3,
            error_pattern="MissingSemanticSnapshot")
        gap_found = True

    return gap_found`}</pre>
                          ),
                        },
                      ]}
                    />
                  </Card>
                </Space>
              ),
            },

            // ─── Chapter 5: The Two Tables Architecture ───────────────
            {
              key: 'tables',
              label: (<span><DatabaseOutlined /> 5. Two Tables</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <DatabaseOutlined style={{ color: '#0066ff' }} /> The Two Tables Architecture
                    </Title>
                    <Paragraph type="secondary">
                      <Text strong>CapabilityGap</Text> records what the system cannot do
                      (open → fixed). <Text strong>CapabilityLearned</Text> records what it
                      has learned (active → stronger). Together they form the closed loop
                      that makes the system smarter over time.
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{GAP_LEARNED_ER_DIAGRAM}</pre>
                  </Card>

                  <Card title={<span><DatabaseOutlined /> CapabilityGap — Field Definitions</span>}>
                    <Paragraph type="secondary">
                      <Text strong>Semantics:</Text> "What I CANNOT do" (pending fix).
                      Written on execution failure and recording-time discovery.
                    </Paragraph>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={GAP_TABLE_FIELDS}
                      columns={[
                        { title: 'Field', dataIndex: 'field', key: 'field',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Type', dataIndex: 'type', key: 'type',
                          render: (v: string) => <Text type="secondary">{v}</Text> },
                        { title: 'Description', dataIndex: 'desc', key: 'desc' },
                      ]}
                    />
                  </Card>

                  <Card title={<span><DatabaseOutlined /> CapabilityLearned — Field Definitions</span>}>
                    <Paragraph type="secondary">
                      <Text strong>Semantics:</Text> "What I LEARNED" (already solved).
                      Written on recording, updated on execution (Confidence up/down).
                    </Paragraph>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={LEARNED_TABLE_FIELDS}
                      columns={[
                        { title: 'Field', dataIndex: 'field', key: 'field',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Type', dataIndex: 'type', key: 'type',
                          render: (v: string) => <Text type="secondary">{v}</Text> },
                        { title: 'Description', dataIndex: 'desc', key: 'desc' },
                      ]}
                    />
                  </Card>

                  <Card title={<span><ThunderboltOutlined /> Confidence Lifecycle</span>}>
                    <Paragraph type="secondary">
                      Confidence is the health score of a learned capability. It starts at
                      0.7 (recording), goes up on execution success, and goes down on
                      failure. Below 0.3, the record is marked stale and the gap reopens.
                    </Paragraph>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={[
                        { key: '1', event: 'Recording (initial write)', change: '0.7 (initial)', result: 'Status=active' },
                        { key: '2', event: 'Execution pass #1', change: '+0.15', result: '0.85, Status=active' },
                        { key: '3', event: 'Execution pass #2', change: '+0.15', result: '1.0 (cap), Status=active' },
                        { key: '4', event: 'Execution fail #1', change: '-0.30', result: '0.4, Status=active' },
                        { key: '5', event: 'Execution fail #2', change: '-0.30', result: '0.1, Status=stale + Gap reopened' },
                      ]}
                      columns={[
                        { title: 'Event', dataIndex: 'event', key: 'event' },
                        { title: 'Confidence Change', dataIndex: 'change', key: 'change',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Result', dataIndex: 'result', key: 'result',
                          render: (v: string) => <Text strong>{v}</Text> },
                      ]}
                    />
                  </Card>

                  <Alert
                    type="success"
                    showIcon
                    message="The closed loop in one sentence"
                    description={(
                      <span>
                        Recording writes <Text strong>Learned</Text> (active, 0.7) →
                        execution validates → Confidence up (pass) or down (fail) →
                        if stale, reopen <Text strong>Gap</Text> → developer fixes →
                        next recording writes <Text strong>Learned</Text> again. Each
                        cycle makes the system smarter.
                      </span>
                    )}
                  />
                </Space>
              ),
            },

            // ─── Chapter 6: HTML Rendering Guide ──────────────────────
            {
              key: 'html',
              label: (<span><BgColorsOutlined /> 6. HTML Guide</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <BgColorsOutlined style={{ color: '#0066ff' }} /> HTML Rendering Guide
                    </Title>
                    <Paragraph type="secondary">
                      How to structure the HTML document: use Tabs for 8-chapter navigation,
                      Collapse for technical details, and ASCII art in <Text code>{'<pre>'}</Text> blocks
                      for diagrams. The goal is a self-contained page that renders without
                      external dependencies (no SVG, no Mermaid required).
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{HTML_STRUCTURE_DIAGRAM}</pre>
                  </Card>

                  <Card title={<span><FileTextOutlined /> Structure Decisions</span>}>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={[
                        { key: '1', decision: 'Tabs vs Sections', choice: 'Tabs (type="card", horizontal)', reason: '8 chapters fit in one row; user can switch without scrolling' },
                        { key: '2', decision: 'Technical details', choice: 'Collapse (default collapsed)', reason: 'Keeps the main flow readable; details available on demand' },
                        { key: '3', decision: 'Diagrams', choice: 'ASCII art in <pre> blocks', reason: 'Portable, no SVG dependency, renders in any browser' },
                        { key: '4', decision: 'Code snippets', choice: '<pre> with monospace font', reason: 'Consistent with diagrams; copy-paste friendly' },
                        { key: '5', decision: 'Callouts', choice: 'Alert (error/warning/success)', reason: 'Color-coded severity; draws attention to defense lines' },
                        { key: '6', decision: 'Tone', choice: 'User-friendly first, technical in Collapse', reason: 'Accessible to non-engineers; depth for engineers' },
                      ]}
                      columns={[
                        { title: 'Decision', dataIndex: 'decision', key: 'decision' },
                        { title: 'Choice', dataIndex: 'choice', key: 'choice',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Reason', dataIndex: 'reason', key: 'reason' },
                      ]}
                    />
                  </Card>

                  <Card title={<span><CodeOutlined /> JSX Expression Ambiguity — Critical Pattern</span>}>
                    <Paragraph type="secondary">
                      In JSX, curly braces <Text code>{'{'}</Text> and <Text code>{'}'}</Text> are
                      interpreted as expression delimiters. If your ASCII diagram or text
                      contains literal curly braces (like <Text code>{'{project}'}</Text>),
                      you MUST escape them to avoid build errors.
                    </Paragraph>
                    <Alert
                      type="error"
                      showIcon
                      message="WRONG — will cause build failure"
                      description={(
                        <pre className={styles.codeBlock} style={{ fontSize: 12, marginTop: 8 }}>{`// JSX interprets {project} as an expression
<Text>recording.gen.yaml > {project}.yaml</Text>
// Error: 'project' is not defined`}</pre>
                      )}
                    />
                    <Alert
                      type="success"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="CORRECT — escape with string literal"
                      description={(
                        <pre className={styles.codeBlock} style={{ fontSize: 12, marginTop: 8 }}>{`// Wrap in a string literal to escape curly braces
<Text>{'recording.gen.yaml > {project}.yaml'}</Text>
// Renders: recording.gen.yaml > {project}.yaml`}</pre>
                      )}
                    />
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="Best practice"
                      description="For ASCII diagrams stored in template literals (backtick strings), curly braces are safe — they are only a problem in JSX text content. Use <pre>{DIAGRAM}</pre> to render."
                    />
                  </Card>

                  <Card title={<span><BgColorsOutlined /> Styling Pattern</span>}>
                    <Paragraph type="secondary">
                      Reuse the <Text code>McpGuide/index.module.less</Text> styles for
                      consistency with other doc pages (ContextCapture, TroubleShootSOP).
                      Key classes: <Text code>guidePage</Text>, <Text code>codeBlock</Text>,{' '}
                      <Text code>hero</Text>, <Text code>contentWrap</Text>.
                    </Paragraph>
                    <Collapse
                      items={[
                        {
                          key: '1',
                          label: 'Import and usage pattern',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`import styles from '../McpGuide/index.module.less';

// Container
<div className={styles.guidePage}>...</div>

// ASCII diagram
<pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>
  {DIAGRAM_CONSTANT}
</pre>

// Hero section
<div className={styles.hero}>
  <div className={styles.heroInner}>
    <h1>Title</h1>
    <p className={styles.heroDesc}>Description</p>
  </div>
</div>`}</pre>
                          ),
                        },
                      ]}
                    />
                  </Card>
                </Space>
              ),
            },

            // ─── Chapter 7: Component & Diagram Cookbook ──────────────
            {
              key: 'cookbook',
              label: (<span><CodeOutlined /> 7. Cookbook</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <CodeOutlined style={{ color: '#0066ff' }} /> Component & Diagram Cookbook
                    </Title>
                    <Paragraph type="secondary">
                      Reusable Ant Design patterns and ASCII diagram templates. Mix and match
                      these to build any chapter of the spec-to-HTML conversion.
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{COOKBOOK_PREVIEW}</pre>
                  </Card>

                  <Card title={<span><BlockOutlined /> Reusable Ant Design Patterns</span>}>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={COOKBOOK_PATTERNS}
                      columns={[
                        { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                        { title: 'Pattern', dataIndex: 'pattern', key: 'pattern',
                          render: (v: string) => <Text strong>{v}</Text> },
                        { title: 'Use Case', dataIndex: 'use', key: 'use' },
                        { title: 'Ant Design Component', dataIndex: 'antComponent', key: 'antComponent',
                          render: (v: string) => <Text code>{v}</Text> },
                      ]}
                    />
                  </Card>

                  <Card title={<span><CodeOutlined /> ASCII Diagram Template</span>}>
                    <Paragraph type="secondary">
                      Follow this template for all ASCII diagrams. Use box-drawing characters
                      for borders and arrows. Keep diagrams under 80 characters wide for
                      readability.
                    </Paragraph>
                    <Collapse
                      items={[
                        {
                          key: '1',
                          label: 'Step 1 — Define the diagram as a template literal',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`const MY_DIAGRAM = \`
┌──────────────────────────────────────┐
│  Box title                           │
│  ┌────────┐    ┌────────┐           │
│  │ Node A │ ── │ Node B │           │
│  └────────┘    └────────┘           │
│        │                             │
│        ▼                             │
│  ┌────────┐                          │
│  │ Node C │                          │
│  └────────┘                          │
└──────────────────────────────────────┘
\`;`}</pre>
                          ),
                        },
                        {
                          key: '2',
                          label: 'Step 2 — Render inside a styled <pre> block',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`<Card title="My Diagram">
  <Paragraph type="secondary">
    Brief description of what the diagram shows.
  </Paragraph>
  <pre
    className={styles.codeBlock}
    style={{ fontSize: 11, lineHeight: 1.5 }}
  >
    {MY_DIAGRAM}
  </pre>
</Card>`}</pre>
                          ),
                        },
                        {
                          key: '3',
                          label: 'Step 3 — Box-drawing character reference',
                          children: (
                            <Table
                              size="small"
                              pagination={false}
                              dataSource={[
                                { key: '1', char: '┌ ┐ └ ┘', use: 'Corners (top-left, top-right, bottom-left, bottom-right)' },
                                { key: '2', char: '─', use: 'Horizontal line' },
                                { key: '3', char: '│', use: 'Vertical line' },
                                { key: '4', char: '├ ┤', use: 'T-junctions (left, right)' },
                                { key: '5', char: '┬ ┴', use: 'T-junctions (top, bottom)' },
                                { key: '6', char: '┼', use: 'Cross junction' },
                                { key: '7', char: '▼ ▲ ◄ ►', use: 'Arrows (down, up, left, right)' },
                                { key: '8', char: '→ ← ↑ ↓', use: 'Thin arrows' },
                              ]}
                              columns={[
                                { title: 'Character', dataIndex: 'char', key: 'char',
                                  render: (v: string) => <Text code style={{ fontSize: 14 }}>{v}</Text> },
                                { title: 'Use', dataIndex: 'use', key: 'use' },
                              ]}
                            />
                          ),
                        },
                      ]}
                    />
                  </Card>

                  <Card title={<span><BulbOutlined /> Chapter Structure Template</span>}>
                    <Paragraph type="secondary">
                      Every chapter follows the same structure: Card with title + intro
                      paragraph + ASCII diagram + Alert callout + Collapse for details.
                    </Paragraph>
                    <Collapse
                      items={[
                        {
                          key: '1',
                          label: 'Standard chapter layout',
                          children: (
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`<Card>
  <Title level={4}>
    <Icon /> Chapter Title
  </Title>
  <Paragraph type="secondary">
    One-sentence summary of the chapter.
  </Paragraph>
  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>
    {DIAGRAM}
  </pre>
</Card>

<Card title={<span><Icon /> Detail Section</span>}>
  <Table dataSource={...} columns={...} />
</Card>

<Alert type="info" showIcon
  message="Key takeaway"
  description="One-sentence summary of the chapter."
/>

<Collapse items={[
  { key: '1', label: 'Technical Details',
    children: <pre>{CODE}</pre> }
]} />`}</pre>
                          ),
                        },
                      ]}
                    />
                  </Card>
                </Space>
              ),
            },

            // ─── Chapter 8: Conversion Checklist ──────────────────────
            {
              key: 'checklist',
              label: (<span><CheckSquareOutlined /> 8. Checklist</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <CheckSquareOutlined style={{ color: '#00a63e' }} /> Conversion Checklist
                    </Title>
                    <Paragraph type="secondary">
                      Quality gates for converting the stepwise-sedimentation spec into an
                      HTML document. Every item must pass before the page is considered
                      production-ready.
                    </Paragraph>
                  </Card>

                  <Card title={<span><CheckSquareOutlined /> Quality Gates</span>}>
                    <Table
                      size="small"
                      pagination={false}
                      dataSource={CHECKLIST_ITEMS}
                      rowKey="key"
                      columns={[
                        { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                        { title: 'Check Item', dataIndex: 'item', key: 'item' },
                        { title: 'Gate', dataIndex: 'gate', key: 'gate', align: 'center' as const,
                          render: (v: string) => <Tag color="blue">{v}</Tag> },
                        {
                          title: 'Status', key: 'status', align: 'center' as const, width: 80,
                          render: () => <CheckCircleTwoTone twoToneColor="#52c41a" />,
                        },
                      ]}
                    />
                  </Card>

                  <Card title={<span><ThunderboltOutlined /> Build Verification</span>}>
                    <Paragraph type="secondary">
                      Run the build command to verify no TypeScript errors and no JSX
                      expression ambiguity.
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`# From the frontend project root
cd CN_Digital_AITesting_MCPPlaywrightWeb

# Build (TypeScript check + Vite bundle)
npm run build

# Expected output:
# > tsc -b && vite build --mode development
# (no errors, no warnings about unused imports)
# dist/ folder generated successfully`}</pre>
                    <Alert
                      type="warning"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Common build failures"
                      description={(
                        <span>
                          1. <Text strong>JSX expression ambiguity</Text>: literal curly
                          braces in text (e.g. <Text code>{'{project}'}</Text>) — fix by
                          wrapping in string literal <Text code>{'{"{project}"}'}</Text>.
                          <br />
                          2. <Text strong>Unused imports</Text>: TypeScript strict mode
                          flags unused imports — remove them.
                          <br />
                          3. <Text strong>Missing CSS module</Text>: if importing a{' '}
                          <Text code>.module.less</Text> that does not exist — reuse
                          McpGuide styles instead.
                        </span>
                      )}
                    />
                  </Card>

                  <Card title={<span><BulbOutlined /> Final Self-Check</span>}>
                    <Timeline
                      items={[
                        { color: 'green', children: 'All 8 chapters present and navigable via Tabs' },
                        { color: 'green', children: '6 ASCII diagrams render correctly in <pre> blocks (no wrapping)' },
                        { color: 'green', children: '3 defense lines have color-coded Alert callouts (red/yellow/green)' },
                        { color: 'green', children: 'Two-table ER diagram shows fields + relationship + lifecycle' },
                        { color: 'green', children: '4-things flowchart shows end-to-end pipeline (user action → DB write)' },
                        { color: 'green', children: 'Collapse sections contain code snippets for technical details' },
                        { color: 'green', children: 'Table components used for field definitions and comparisons' },
                        { color: 'green', children: 'No Chinese characters anywhere in the page (all English)' },
                        { color: 'green', children: 'npm run build passes with zero errors' },
                        { color: 'green', children: 'Page renders without white screen (no runtime errors)' },
                      ]}
                    />
                  </Card>

                  <Alert
                    type="success"
                    showIcon
                    message="Done!"
                    description={(
                      <span>
                        If all checklist items pass, the spec-to-HTML conversion is
                        complete. The page is self-contained: anyone reading it can
                        understand the Stepwise Sedimentation design and reproduce it as a
                        visual HTML document.
                      </span>
                    )}
                  />
                </Space>
              ),
            },
            // ─── Chapter 9: V6/V7 Coaching ───────────────────────────
            {
              key: 'v6-v7',
              label: (<span><ExperimentOutlined /> 9. V6/V7 Coaching</span>),
              children: (
                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                  <Card>
                    <Title level={4} style={{ marginBottom: 12 }}>
                      <ExperimentOutlined style={{ color: '#0066ff' }} /> V6/V7 Coaching
                    </Title>
                    <Paragraph type="secondary">
                      Coaching for V6/V7 new concepts and key case fixes (B7, B9). Each
                      card below covers one concept: what changed, why it matters, and
                      how to verify your changes. Use this chapter as a quick onboarding
                      guide when you touch IntentHint schema, FastPath cache, helper
                      manifests, modal detection, AutoJob SQL, or the V7 three-tier
                      architecture.
                    </Paragraph>
                    <Alert
                      type="info"
                      showIcon
                      message="How to read this chapter"
                      description={(
                        <span>
                          Each coaching card is self-contained. You can read them in any
                          order. The <Text strong>Coaching point</Text> alert in each card
                          is the single sentence to remember; the <Text strong>How to
                          verify</Text> alert tells you how to confirm your change works.
                        </span>
                      )}
                    />
                  </Card>

                  {/* Coaching 1: IntentHint Schema */}
                  <Card title={<span><BuildOutlined /> Coaching 1 — Why IntentHint Schema Matters (V6 P1)</span>}>
                    <Paragraph>
                      <Text strong>Concept:</Text> IntentHint is the structured JSON that
                      guides step execution (action, target_type, label, value, assertion,
                      and so on). It is the contract between the recorder, the LLM router,
                      and the FastPath cache.
                    </Paragraph>
                    <Paragraph>
                      <Text strong>Before V6 P1:</Text> No schema validation. Developers
                      added ad-hoc fields. P-Fix patches accumulated to handle drift
                      (around 20 patches). &quot;Yesterday passed, today failed&quot; was
                      a common symptom.
                    </Paragraph>
                    <Paragraph>
                      <Text strong>V6 P1 Fix:</Text> Pydantic{' '}
                      <Text code>{'extra="forbid"'}</Text> — any unknown field fails fast.
                      C# mirror <Text code>IntentHintRecord.Validate</Text> for backend.
                    </Paragraph>
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Coaching point"
                      description={(
                        <span>
                          When you add a new IntentHint field, you MUST update BOTH the
                          Pydantic model (MCP) AND the C# IntentHintRecord class
                          (backend). Schema drift is now impossible — it fails fast at
                          the boundary.
                        </span>
                      )}
                    />
                    <Alert
                      type="success"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="How to verify"
                      description={(
                        <span>
                          If your step fails with an &quot;unknown field&quot; error,
                          check that your IntentHint JSON matches the Pydantic model
                          exactly. The error message names the offending field.
                        </span>
                      )}
                    />
                  </Card>

                  {/* Coaching 2: TemplateHash */}
                  <Card title={<span><SyncOutlined /> Coaching 2 — Detecting Stale FastPath Cache (V6 P5 TemplateHash)</span>}>
                    <Paragraph>
                      <Text strong>Concept:</Text> FastPath caches generated scripts in
                      CapabilityLearned (DB). When template code changes, cached scripts
                      become stale and a FastPath hit can run a script that no longer
                      matches the template.
                    </Paragraph>
                    <Paragraph>
                      <Text strong>Before V6 P5:</Text> No way to detect template changes.
                      Developer A edits a template, Developer B case fails on FastPath hit
                      with a stale script and the failure looks mysterious.
                    </Paragraph>
                    <Paragraph>
                      <Text strong>V6 P5 Fix:</Text> TemplateHash column.{' '}
                      <Text code>template_base.py</Text> computes SHA-256 of templates at
                      startup. <Text code>GetByFourTupleAsync</Text> checks{' '}
                      <Text code>{'stored_hash == current_hash'}</Text>. If mismatch,
                      SKIP FastPath (falls through to LLM).
                    </Paragraph>
                    <Alert
                      type="warning"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Log marker"
                      description={(
                        <pre className={styles.codeBlock} style={{ fontSize: 12, marginTop: 8 }}>{`[StepExecutor-FastPath] StepN: SKIP (template_hash mismatch: cached=abc vs current=def)`}</pre>
                      )}
                    />
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="Coaching point"
                      description={(
                        <span>
                          When you edit ANY template file
                          (<Text code>shared_ui_helpers.py.tpl</Text>,{' '}
                          <Text code>project page_template.py.tpl</Text>), all
                          CapabilityLearned records with the old hash will MISS on next
                          run. This is CORRECT behavior — they will re-sediment with the
                          new template on next LLM success.
                        </span>
                      )}
                    />
                    <Alert
                      type="success"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="How to verify"
                      description={(
                        <span>
                          After editing a template, check MCP log for{' '}
                          <Text code>{'SKIP (template_hash mismatch'}</Text> messages on
                          the next run. A flurry of such messages is expected; they
                          should stop after the affected cases re-sediment.
                        </span>
                      )}
                    />
                  </Card>

                  {/* Coaching 3: HelperManifest + Test Impact Map */}
                  <Card title={<span><AppstoreOutlined /> Coaching 3 — Using HelperManifest + Test Impact Map (V6 P7+P8)</span>}>
                    <Paragraph>
                      <Text strong>Concept:</Text> HelperManifest (P7) shows all helpers
                      in one view. Test Impact Map (P8) shows which cases use which
                      helpers. Together they answer &quot;before I edit this helper, who
                      will be affected?&quot;
                    </Paragraph>
                    <Paragraph>
                      <Text strong>V6 P7 artifact:</Text>{' '}
                      <Text code>CN_Digital_AITesting_MCPPlaywrightCMP/helper_manifest.json</Text>{' '}
                      (auto-generated on MCP startup)
                    </Paragraph>
                    <Paragraph>
                      <Text strong>V6 P8 artifact:</Text>{' '}
                      <Text code>CN_Digital_AITesting_MCPPlaywrightCMP/test_impact_map.json</Text>{' '}
                      (auto-generated)
                    </Paragraph>
                    <Paragraph>
                      <Text strong>V6 P9 UI:</Text> Top nav → Docs dropdown → Helper
                      Manifest (or URL <Text code>/helper-manifest</Text>)
                    </Paragraph>
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Coaching point"
                      description={(
                        <span>
                          Before editing a helper, check HelperManifest to see if it is{' '}
                          <Text code>shared</Text> (used by multiple projects) or{' '}
                          <Text code>overridden</Text> (project-specific override). Check
                          Test Impact Map to see which cases will be affected.
                        </span>
                      )}
                    />
                    <Paragraph type="secondary" style={{ marginTop: 12 }}>
                      <Text strong>Workflow:</Text>
                    </Paragraph>
                    <Timeline
                      items={[
                        { color: 'blue', children: 'Open HelperManifest UI (/helper-manifest)' },
                        { color: 'blue', children: 'Search for the helper you plan to edit' },
                        { color: 'blue', children: 'Check the "shared" badge — if shared, your edit affects ALL projects' },
                        { color: 'blue', children: 'Check the "impact_map.helpers" section — see which cases use this helper' },
                        { color: 'green', children: 'After editing, run the affected cases as regression test' },
                      ]}
                    />
                    <Alert
                      type="success"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="How to verify"
                      description={(
                        <span>
                          If HelperManifest shows &quot;4 dead code&quot; helpers, these
                          are defined but never called. Safe to delete.
                        </span>
                      )}
                    />
                  </Card>

                  {/* Coaching 4: Modal Detection Failure (B7) */}
                  <Card title={<span><BugOutlined /> Coaching 4 — Diagnosing Modal Detection Failure (B7 Case)</span>}>
                    <Paragraph>
                      <Text strong>Concept:</Text> L1 verify uses{' '}
                      <Text code>side_effect_detector.py</Text> to detect if a modal
                      appeared after a click. If <Text code>modal_count=0</Text>, verify
                      reports <Text code>MODAL_NOT_OPENED</Text> and fails the step.
                    </Paragraph>
                    <Alert
                      type="error"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="B7 Symptom"
                      description={(
                        <span>
                          centrifuge_pricing Step 7 &quot;Click the Create button&quot;
                          failed with <Text code>MODAL_NOT_OPENED</Text>. All HealSignal
                          logs showed{' '}
                          <Text code>HasModal=False(btns=0)</Text>. But user confirmed
                          the modal was visible on screen.
                        </span>
                      )}
                    />
                    <Paragraph style={{ marginTop: 12 }}>
                      <Text strong>Root cause:</Text> centrifuge_pricing uses radix-ui
                      Dialog (shadcn-dialog), NOT Ant Design. The original 3 selectors
                      missed it:
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`.ant-modal-wrap                                # Ant Design only
.el-dialog                                     # Element UI only
[role="dialog"][aria-modal="true"]             # W3C standard, radix-ui lacks aria-modal`}</pre>
                    <Paragraph style={{ marginTop: 12 }}>
                      <Text strong>Fix:</Text> Added 4 new selectors in{' '}
                      <Text code>side_effect_detector.py</Text> L47-52:
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`[data-radix-dialog-content]
[role="dialog"][data-state="open"]
.shadcn-dialog:not([hidden]):not([style*="display: none"])
[vaul-drawer]`}</pre>
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Coaching point"
                      description={(
                        <span>
                          When L1 verify reports <Text code>modal_appeared=False</Text>{' '}
                          but you can SEE the modal on screen, ALWAYS check the project
                          UI library. The detector covers Ant Design, Element UI, W3C
                          standard, radix-ui, shadcn, vaul. If the project uses a
                          different UI library, add its selector here.
                        </span>
                      )}
                    />
                    <Paragraph type="secondary" style={{ marginTop: 12 }}>
                      <Text strong>Diagnostic steps:</Text>
                    </Paragraph>
                    <Timeline
                      items={[
                        { color: 'blue', children: 'Check audit-dom JSON for the target project — what dialog class/attribute is used?' },
                        { color: 'blue', children: 'Check MCP log for modal_count value — if 0, detector missed it' },
                        { color: 'blue', children: 'Add the project dialog selector to side_effect_detector.py' },
                        { color: 'green', children: 'Restart MCP, re-run the case' },
                      ]}
                    />
                  </Card>

                  {/* Coaching 5: AutoJob Slow SQL (B9) */}
                  <Card title={<span><DashboardOutlined /> Coaching 5 — Diagnosing AutoJob Slow SQL (B9 Case)</span>}>
                    <Paragraph>
                      <Text strong>Concept:</Text> AutoJob queries
                      TestCaseRunHistoryEntity to find Running cases. If the query is
                      slow, AutoJob cannot schedule new cases and the ADO.NET connection
                      pool gets exhausted.
                    </Paragraph>
                    <Alert
                      type="error"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="B9 Symptom"
                      description={(
                        <span>
                          AutoJob queries took 18+ seconds on Azure SQL. ADO.NET
                          connection pool exhausted. Case scheduling blocked.
                        </span>
                      )}
                    />
                    <Paragraph style={{ marginTop: 12 }}>
                      <Text strong>Root cause:</Text>{' '}
                      <Text code>GetList(new TestCaseRunHistoryParam())</Text> was a
                      SELECT * loading three large Base64 fields:
                    </Paragraph>
                    <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`ActualResult        (1MB+   — full step-by-step evidence)
TestStepComplete    (500KB+ — standardized step JSON with intent_hint)
IssueSummary        (variable)`}</pre>
                    <Paragraph style={{ marginTop: 12 }}>
                      <Text strong>Fix:</Text> New{' '}
                      <Text code>{'GetRunningLightListByProjectAsync(long? projectId, List<TestCaseRunStatus> runningStatuses)'}</Text>{' '}
                      with <Text code>.Select()</Text> projection excluding big Base64
                      fields. Three call sites updated.
                    </Paragraph>
                    <Alert
                      type="success"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Result"
                      description="18s+ → less than 500ms. ADO.NET connection pool freed."
                    />
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="Coaching point"
                      description={(
                        <span>
                          When a table has Base64 or large VARCHAR(MAX) fields,
                          list/concurrency queries MUST use{' '}
                          <Text code>.Select()</Text> projection. Never call{' '}
                          <Text code>GetList(param)</Text> on tables with blob columns
                          unless you genuinely need every column.
                        </span>
                      )}
                    />
                    <Paragraph type="secondary" style={{ marginTop: 12 }}>
                      <Text strong>Diagnostic steps:</Text>
                    </Paragraph>
                    <Timeline
                      items={[
                        { color: 'blue', children: 'Check Azure SQL query duration logs — if greater than 5s, investigate' },
                        { color: 'blue', children: 'Check ADO.NET connection pool — if exhausted, queries are queuing' },
                        { color: 'blue', children: 'Grep for GetList(new calls on tables with blob columns' },
                        { color: 'green', children: 'Replace with .Select() projection method' },
                      ]}
                    />
                  </Card>

                  {/* Coaching 6: V7 Three-Tier Architecture */}
                  <Card title={<span><ApartmentOutlined /> Coaching 6 — V7 Three-Tier Architecture (When to Use Shared vs Project-Specific)</span>}>
                    <Paragraph>
                      <Text strong>Concept:</Text> V7 introduces three tiers: Shared
                      Library + Project Layer + Runtime Layer. The goal is to stop
                      duplicating the same helper across projects and to make UI-library
                      quirks a pack-level concern.
                    </Paragraph>
                    <Table
                      size="small"
                      pagination={false}
                      style={{ marginTop: 12 }}
                      dataSource={[
                        { key: '1', tier: 'Tier 1 — Shared Library (NEW in V7)', location: 'shared_actions/ + shared_packs/', contents: 'login, form_submit, table_filter, modal_confirm, menu_navigate, verify_common + ant_design_pack, element_plus_pack, shadcn_pack, native_pack' },
                        { key: '2', tier: 'Tier 2 — Project Layer (preserved)', location: 'probe.yaml + recording.gen.yaml + page_template.py.tpl', contents: 'Project-specific overrides ONLY' },
                        { key: '3', tier: 'Tier 3 — Runtime Layer (preserved)', location: 'MCP runtime', contents: 'L0 → L8 fallback chain' },
                      ]}
                      columns={[
                        { title: 'Tier', dataIndex: 'tier', key: 'tier',
                          render: (v: string) => <Text strong>{v}</Text> },
                        { title: 'Location', dataIndex: 'location', key: 'location',
                          render: (v: string) => <Text code>{v}</Text> },
                        { title: 'Contents', dataIndex: 'contents', key: 'contents' },
                      ]}
                    />
                    <Paragraph style={{ marginTop: 12 }}>
                      <Text strong>Composition rule:</Text>{' '}
                      <Text code>{'deep_merge(shared_pack > shared_actions > project_probe > project_recording)'}</Text>
                    </Paragraph>
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginTop: 12 }}
                      message="Coaching point — decision tree"
                      description={(
                        <span>
                          When adding a new helper, ask:
                          <br />
                          1. Is this helper generic (e.g., &quot;click button by
                          label&quot;)? → Add to{' '}
                          <Text code>shared_actions/</Text>
                          <br />
                          2. Is this helper UI-library-specific (e.g., &quot;click Ant
                          Design modal close button&quot;)? → Add to{' '}
                          <Text code>{'shared_packs/<ui_lib>_pack.yaml'}</Text>
                          <br />
                          3. Is this helper project-specific (e.g., &quot;click
                          centrifuge Create Pricing Plan button&quot;)? → Add to project{' '}
                          <Text code>page_template.py.tpl</Text>
                        </span>
                      )}
                    />
                    <Alert
                      type="warning"
                      showIcon
                      style={{ marginTop: 8 }}
                      message="V7 status"
                      description={(
                        <span>
                          NOT yet started. Spec written to §10.9.{' '}
                          <Text code>shared_actions/</Text> directory NOT created. Per
                          user constraint: &quot;cross-project reuse as a separate V7
                          phase&quot;.
                        </span>
                      )}
                    />
                  </Card>

                  <Alert
                    type="success"
                    showIcon
                    message="Chapter summary"
                    description={(
                      <span>
                        Six coaching points, one per card: (1) IntentHint schema fails
                        fast on drift, (2) TemplateHash auto-invalidates stale FastPath
                        cache, (3) HelperManifest + Test Impact Map show blast radius
                        before you edit, (4) modal detection covers six UI libraries —
                        add a selector if yours is missing, (5) never SELECT * tables
                        with blob columns, (6) V7 three-tier composition rule. If you
                        remember nothing else, remember the coaching point alert in
                        each card.
                      </span>
                    )}
                  />
                </Space>
              ),
            },
          ]}
        />
      </div>
    </div>
  );
}
