import { useState } from 'react';
import { Card, Tag, Timeline, Typography, Collapse, Space, Alert, Tabs, Table, Descriptions, Row, Col, Statistic, Divider, Steps, List, Checkbox, Badge, Progress } from 'antd';
import {
  CheckCircleTwoTone,
  CheckCircleFilled,
  CloseCircleFilled,
  ToolOutlined,
  LoginOutlined,
  RocketOutlined,
  AimOutlined,
  GlobalOutlined,
  FileTextOutlined,
  CloudServerOutlined,
  CheckOutlined,
  ScanOutlined,
  DatabaseOutlined,
  ThunderboltOutlined,
  ShareAltOutlined,
  BugOutlined,
  CodeOutlined,
  BulbOutlined,
  TeamOutlined,
  NodeIndexOutlined,
  FileSearchOutlined,
  DeploymentUnitOutlined,
  PlayCircleOutlined,
  VideoCameraOutlined,
  TrophyOutlined,
  FireOutlined,
  ExperimentOutlined,
  ExclamationCircleOutlined,
  EyeOutlined,
  BarChartOutlined,
  ProjectOutlined,
  ClusterOutlined,
  BranchesOutlined,
  SafetyCertificateOutlined,
  HistoryOutlined,
  ApiOutlined,
  BuildOutlined,
  SwapOutlined,
  InfoCircleOutlined,
  TableOutlined,
  ApartmentOutlined,
  SafetyOutlined,
  AuditOutlined,
  WarningOutlined,
  BookOutlined,
  CheckSquareOutlined,
  ConsoleSqlOutlined,
  FundViewOutlined,
  LockOutlined,
  ControlOutlined,
  CarryOutOutlined,
  ExceptionOutlined,
  UserOutlined,
  SyncOutlined,
  TagOutlined,
} from '@ant-design/icons';
import styles from './index.module.less';
import OntologyConfigStep from './OntologyConfigStep';

const { Title, Paragraph, Text } = Typography;

/* ============================================================
 * New Project Onboarding — OneForma Case Study
 *
 * Audience: 1 Product Manager + 2 Business Analysts (non-engineers)
 * Goal: After reading this page, a brand-new project owner can
 *       confidently onboard a project end-to-end:
 *       Login → Architecture → File Structure → Probe Semantic
 *       Definitions → Inject Fast-Path into Templates → Run
 *
 * Real case: OneForma (ch-stg-web.oneforma2.com)
 *   - 17 pages probed
 *   - 4 executors (form / table / page / modal) wired to fast-path
 *   - Run time: 9s → 1.5s per locator (6x speedup)
 *
 * Real case: Testing Coworker (localhost:5173)
 *   - Dogfooding case study — the project tests itself (self-testing)
 *   - 16 pages with runtime test_points
 *   - 524 cases (2026-08-06 snapshot) auto-generated via harness pipeline (~8 seconds)
 *   - 7-stage pipeline (3 phases): source_probe → runtime_census → semantic_builder
 *     → semantic_finalize → case_generator → validation → import_postprocess
 *   - Key insight: a new project gets ALL the experience automatically by
 *     running one command — no manual test case writing needed.
 * ============================================================ */

// ─── Diagram constants ───────────────────────────────────────────────

// 0. Hero — 7-step smooth onboarding pipeline (v3: adds Step 2 Ontology config)
const PIPELINE_DIAGRAM = `┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                                                                                            │
│   ① Register   ② Configure   ③ Configure   ④ Probe       ⑤ Sample    ⑥ Wire    ⑦ Smoke   │
│   Project URL  Ontology      Login        17 Pages     Recording   Fast-Path  Run       │
│   (PM, 5 min)  (User, 5-10m) Strategy     (Auto, 5m)  (User, 5m)  (Dev,15m)  (QA,10m)  │
│                  ★NEW       (Dev,10 min)                ★NEW                              │
│                  5-10 min                              教练带一遍                          │
│                  user input                            播种 recording.gen.yaml            │
│                  OR inferred                                                            │
│                                                                                            │
│        ┌──────────────────── ONEFORMA CASE ──────────────────────┐                          │
│        │  URL: ch-stg-web.oneforma2.com                          │                          │
│        │  Login: test_superadmin@centific.com (SuperAdmin)       │                          │
│        │  Pages: 17 (5 modules: PM/RM/PYM/UM/EMT)                │                          │
│        │  Framework detected: ElementUI + ofmain-* custom layer  │                          │
│        │  Fast-path injected: form / table / page / modal         │                          │
│        │  Sample Recording: 2 typical ops recorded (login + form) │                          │
│        └──────────────────────────────────────────────────────────┘                          │
│                                                                                            │
└────────────────────────────────────────────────────────────────────────────────────────────┘`;

// 0b. Testing Coworker — dogfooding case study (self-testing)
const TESTING_COWORKER_DIAGRAM = `┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                                                                                            │
│   Testing Coworker — Dogfooding Case Study (self-testing)                                  │
│                                                                                            │
│   URL: localhost:5173 (self)                                                               │
│   Login: admin / 123456                                                                    │
│   Pages: 32 (probed by static_probe)                                                       │
│   Search boxes: 67 (across 11 pages)                                                       │
│   Cases generated: 24 (19 passed audit, 5 in fix_loop)                                     │
│   Pipeline (7 stages, 3 phases): source_probe → runtime_census → semantic_builder →      │
│             semantic_finalize → case_generator → validation → import_postprocess          │
│                                                                                            │
│   Key insight: Harness pipeline auto-generates test cases from probe results.              │
│   No manual test case writing needed — just run the pipeline and review.                   │
│                                                                                            │
└────────────────────────────────────────────────────────────────────────────────────────────┘`;

// 1. 3-tier architecture
const ARCH_DIAGRAM = `┌─ FRONTEND (Vite + React + Ant Design) ──────────┐   port 5173
│  src/pages/NewProjectOnline/                     │
│    ↑ This page you are reading                   │
│  src/pages/SiteDetail/commponents/testCasePage/  │
│    ↑ Test case editor                            │
└──────────────────────────┬───────────────────────┘
                           │  HTTP /api/* (JSON)
                           ▼
┌─ BACKEND (ASP.NET Core 8 + EF Core) ─────────────┐   port 5001
│  YiSha.Web/YiSha.Admin.WebApi/                   │
│   ├─ TestCaseController   (DirectRun, BatchRun)  │
│   ├─ CliRunBLL            (preprocess + queue)   │
│   ├─ CaseExecutionOrchestrator (step loop)       │
│   └─ OrchestratorStepExecutor (LLM route→MCP)    │
└──────────────────────────┬───────────────────────┘
                           │  MCP HTTP (StreamableHTTP)
                           ▼
┌─ MCP SERVER (Python + Playwright) ───────────────┐   port 8002
│  CN_Digital_AITesting_MCPPlaywrightCMP/          │
│   ├─ src/mcp_server/nl_tools_registry.py  (route)│
│   ├─ src/mcp_server/projects/oneforma/   ★ NEW   │
│   │   ├─ form_executor.py  + form_template.py.tpl│
│   │   ├─ table_executor.py + table_template.py.tpl
│   │   ├─ page_executor.py  + page_template.py.tpl│
│   │   └─ modal_executor.py + modal_template.py.tpl
│   ├─ src/playwright_server/login/oneforma_login.py ★
│   ├─ scripts/probes/probe_oneforma_auto.py   ★   │
│   └─ config/scan_profiles/oneforma.yaml  ★       │
└──────────────────────────────────────────────────┘`;

// 2. Login routing — domain → strategy
const LOGIN_ROUTING_DIAGRAM = `┌─ LoginRouter (login/__init__.py) ──────────────────────────────────┐
│                                                                     │
│  User starts a Test Case → backend opens browser → MCP login()     │
│                                                                     │
│   target_url = "https://ch-stg-web.oneforma2.com/webapp/pm/..."   │
│        │                                                            │
│        ▼                                                            │
│   LoginRouter.route(target_url)                                     │
│        │  parse hostname → "ch-stg-web.oneforma2.com"               │
│        ▼                                                            │
│   ┌─────────────────────────────────────────────────────┐           │
│   │  Strategy Registry (first-match wins, cached)       │           │
│   │                                                      │           │
│   │  • OneFormaLoginStrategy  ← matches oneforma*       │           │
│   │  • FlowLoginStrategy      ← matches flow*           │           │
│   │  • Default                ← fallback                │           │
│   └─────────────────────────────────────────────────────┘           │
│        │                                                            │
│        ▼                                                            │
│   OneFormaLoginStrategy.do_login(page, credentials):               │
│     1. Fill email    → input[class='el-input__inner'][type='text']│
│     2. Fill password → input[type='password']                      │
│     3. Click login   → button:has-text('Sign in')                  │
│     4. Wait for OTP  → input.el-input__inner (TOTP)                │
│     5. Generate OTP  → pyotp.TOTP(extensionSecret).now()           │
│     6. Submit OTP    → button:has-text('Submit')                   │
│     7. Wait dashboard → URL leaves /login or /mfa                  │
│                                                                     │
│   ★ Key fix: do_login's old DASHBOARD_INDICATORS used ofb-* class  │
│     selectors; OneForma redesigned to ofmain-* → strategy reported  │
│     "login failed" but URL already on dashboard. Fixed by checking  │
│     URL only (leaves login/mfa = success).                          │
└─────────────────────────────────────────────────────────────────────┘`;

// 3. Probe script — what it does
const PROBE_FLOW_DIAGRAM = `┌─ scripts/probes/probe_oneforma_auto.py ────────────────────────────┐
│                                                                     │
│  Input:  test_superadmin@centific.com (SuperAdmin, UAT env)        │
│  Output: config/scan_profiles/oneforma.gen.yaml + DB rows          │
│                                                                     │
│  ┌── Step 1: Launch persistent browser ──────────────────┐         │
│  │  Chromium + storage_state cache (.probe_auth/oneforma)│         │
│  │  First run: auto-login via OneFormaLoginStrategy      │         │
│  │  Subsequent runs: storage_state reused, skip login    │         │
│  └───────────────────────────────────────────────────────┘         │
│                          │                                          │
│                          ▼                                          │
│  ┌── Step 2: For each of 17 pages ───────────────────────┐         │
│  │  page.goto(url, wait_until="domcontentloaded")         │         │
│  │  await asyncio.sleep(2)  # Vue render settle           │         │
│  │  page.evaluate(DOM_PROBE_JS)                           │         │
│  │    ├─ detect framework (ElementUI / AntDesign / ...)   │         │
│  │    ├─ detect form container (.el-form / .ant-form)     │         │
│  │    ├─ detect table container (.el-table / .ant-table)  │         │
│  │    ├─ detect menu (.ofmain-dropdown__default)          │         │
│  │    └─ detect button (.el-button)                       │         │
│  └───────────────────────────────────────────────────────┘         │
│                          │                                          │
│                          ▼                                          │
│  ┌── Step 3: Merge & publish ────────────────────────────┐         │
│  │  merge_snapshots(per_page_results)                     │         │
│  │    → one global semantic_snapshot (project-level)      │         │
│  │  write_gen_yaml() → oneforma.gen.yaml (do_not_edit)    │         │
│  │  db_append() → AuditDomRecordEntity (46 rows)          │         │
│  └───────────────────────────────────────────────────────┘         │
└─────────────────────────────────────────────────────────────────────┘`;

// 4. ★ The Fast-Path principle — before vs after
const FASTPATH_PRINCIPLE_DIAGRAM = `┌─ WITHOUT Fast-Path (legacy) ───────────────────────────────────────┐
│                                                                     │
│  Form location = 6-layer cascade, each layer tries + waits 1.5s     │
│                                                                     │
│    try .ant-modal-content:visible form   (1.5s) → miss             │
│    try .ant-modal-content:visible        (1.5s) → miss             │
│    try .ant-popover-content:visible      (1.5s) → miss             │
│    try .ant-form                          (1.5s) → miss (OneForma!)│
│    try .el-form                           (1.5s) → HIT ✓           │
│    fallback: page                         (0s)                     │
│                                                                     │
│  Total: ~9 seconds per form locator call                            │
│  Same cascade runs for table (4 layers ~6s) and button             │
└─────────────────────────────────────────────────────────────────────┘

┌─ WITH Fast-Path (semantic_snapshot injected) ──────────────────────┐
│                                                                     │
│  Template Line 3:  _semantic_snapshot = _json.loads('{...}')        │
│                                                                     │
│    async def _locate_form():                                        │
│        # FAST-PATH (try first, 1 query)                             │
│        _snap = _semantic_snapshot.get("form", {})                   │
│        _container = _snap.get("container")  # ".el-form"            │
│        if _container:                                               │
│            _el = page.locator(_container).first                     │
│            if await _el.is_visible(timeout=500):                    │
│                return ("snapshot-form", _el)   ← HIT, done ✓        │
│        # FALLBACK (only if fast-path misses — 100% backward compat) │
│        try .ant-modal-content:visible form ...                      │
│                                                                     │
│  Total: ~1.5 seconds per locator call (6x faster)                   │
└─────────────────────────────────────────────────────────────────────┘`;

// 5. ★ Last-mile wiring — the 3 aligned components
const LAST_MILE_DIAGRAM = `┌─ The Last Mile: oneforma.yaml → Executor Template (3 aligned parts) ──┐
│                                                                       │
│  oneforma.yaml + oneforma.gen.yaml  (deep-merged at runtime)          │
│    semantic_snapshot:                                                 │
│      form: { container: ".el-form", item_label: ".el-form-item__label",│
│              input_field: ".el-input__inner",                          │
│              modal_form: ".el-dialog:visible form.el-form" }          │
│      table: { container: ".el-table", row: ".el-table__body tr",      │
│               cell: ".el-table__body td" }                            │
│      button: { container: ".el-button" }                              │
│      menu:    { submenu_title: ".ofmain-dropdown__default" }          │
│                                                                       │
│         │ ①  Loader reads YAML                                        │
│         ▼                                                             │
│  config_loader.get_semantic_snapshot(project="oneforma")              │
│    └─► deep-merge oneforma.gen.yaml + oneforma.yaml                   │
│        (manual oneforma.yaml wins on conflict)                        │
│        → returns dict: {"form": {"container": ".el-form", ...}, ...}  │
│                                                                       │
│         │ ②  Injector substitutes placeholder                         │
│         ▼                                                             │
│  build_oneforma_form_executor_sample_code(intent_json)                │
│    ├─ load templates/form_template.py.tpl                             │
│    ├─ replace __INTENT_JSON__  →  '{"action":"fill",...}'             │
│    └─ ★ replace __SEMANTIC_SNAPSHOT_JSON__                            │
│           →  '{"form":{"container":".el-form",...},"table":{...}}'    │
│                                                                       │
│         │ ③  Template consumes at runtime                             │
│         ▼                                                             │
│  Sample code runs inside page.evaluate():                             │
│    Line 1:  import json as _json                                      │
│    Line 2:  _intent = _json.loads('{"action":"fill",...}')            │
│    Line 3:  _semantic_snapshot = _json.loads('{"form":{...}}')  ★     │
│    ...                                                                 │
│    async def _locate_form():                                          │
│        # FAST-PATH                                                    │
│        _snap_form = _semantic_snapshot.get("form", {})                │
│        if _snap_form:                                                 │
│            _modal = page.locator(_snap_form["modal_form"]).first      │
│            if await _modal.is_visible(timeout=500): return ...        │
│            _container = page.locator(_snap_form["container"]).first   │
│            if await _container.is_visible(timeout=500): return ...    │
│        # FALLBACK (preserved for resilience)                          │
│        try: page.locator(".ant-modal-content:visible form") ...      │
│                                                                       │
│  ★ Result: 1 query (1.5s) instead of 6-layer cascade (9s)            │
└───────────────────────────────────────────────────────────────────────┘`;

// 6. Run principle — end-to-end test execution
const RUN_PRINCIPLE_DIAGRAM = `┌─ Test Case Run — End-to-End Flow ──────────────────────────────────┐
│                                                                     │
│  1. User clicks "Run from start" on a OneForma test case            │
│     (Frontend, port 5173)                                           │
│        │                                                            │
│        ▼                                                            │
│  2. POST /api/DirectRun → TestCaseController                        │
│     (Backend, port 5001)                                            │
│        │                                                            │
│        ▼                                                            │
│  3. CliRunBLL.BatchPreprocessAsync                                  │
│     • Replace {timestamp} / {guid} variables                        │
│     • Build StructuredIntent for each step                          │
│        │                                                            │
│        ▼                                                            │
│  4. CaseExecutionOrchestrator (step loop)                           │
│     For each step:                                                  │
│       ├─ ReplaceVariablesAsync (lock script vars)                   │
│       ├─ OrchestratorStepExecutor                                   │
│       │    ├─ LLM routes intent → context (form/table/page/modal)   │
│       │    ├─ effective_project = "oneforma" (URL auto-detect)      │
│       │    └─ action_codegen_build("oneforma_form", intent, ...)   │
│        │       │                                                    │
│        │       ▼                                                    │
│  5. MCP Server receives structured_intent_executor(intent_json)     │
│     (port 8002)                                                     │
│        │                                                            │
│        ▼                                                            │
│  6. build_oneforma_form_executor_sample_code(intent_json):          │
│     • Load form_template.py.tpl                                     │
│     • Replace __INTENT_JSON__                                       │
│     • ★ get_semantic_snapshot("oneforma") → replace                 │
│       __SEMANTIC_SNAPSHOT_JSON__                                    │
│     • Return final sample_code string                               │
│        │                                                            │
│        ▼                                                            │
│  7. page.evaluate(sample_code)  ← Playwright executes in browser    │
│     • _locate_form() → FAST-PATH hit (.el-form, 1.5s)               │
│     • _locate_input(label="Job Title") → .el-form-item__label match │
│     • fill("Software Engineer")                                     │
│     • return {"status": "passed"}                                   │
│        │                                                            │
│        ▼                                                            │
│  8. Result flows back: MCP → Backend → Frontend → User sees ✓       │
└─────────────────────────────────────────────────────────────────────┘`;

// 7. OneForma 17-page case study — actual probe result
const ONEFORMA_GEN_YAML = `# config/scan_profiles/oneforma.gen.yaml  (auto-generated, do_not_edit)
semantic_snapshot:
  form:
    input_field: .el-input__inner
    item_label: .el-form-item__label
    container: .el-form
  table:
    container: .el-table
    row: .el-table__body tr
    cell: .el-table__body td
    header_row: .el-table__header tr
  icon: i
  button:
    container: .el-button
  dropdown:
    container: .ofmain-dropdown
  menu:
    submenu_title: .ofmain-dropdown__default
  framework: OneForma
_probe_meta:
  auto_generated: true
  source: scripts/probes/probe_lib.py
  do_not_edit: true
  merge_strategy: .gen.yaml (auto) deep-merged with .yaml (manual); manual wins`;

// ─── Recording 语义学习闭环（v2 新增）──────────────────────────────

// 8. Recording = 教练带一遍 概念图
const RECORDING_CONCEPT_DIAGRAM = `┌─ 录制 = 教练带一遍（Live Learning）──────────────────────────────────┐
│                                                                     │
│  现有学习机制：从失败学（被动、偶发）                                  │
│  ┌───────────────┬───────────────┬─────────────────────┐           │
│  │ AutoHealer    │ EAD           │ CapabilityGap        │           │
│  │ CSS 选择器    │ 标签别名      │ 缺口记录             │           │
│  │ icon 定位失败 │ label 不匹配  │ LLM 路由无 builder   │           │
│  └───────────────┴───────────────┴─────────────────────┘           │
│  问题：失败是偶发的，学习机会少                                      │
│                                                                     │
│  ─────────────────────────────────────────────────────────────      │
│                                                                     │
│  录制的新角色：从成功学（主动、常态）                                  │
│  ┌─────────────────────────────────────────────────┐               │
│  │  用户 pause 后手动操作一遍给系统看               │               │
│  │  系统学到的不仅是"点了什么"，还有"怎么点成功的"  │               │
│  └─────────────────────────────────────────────────┘               │
│         ↓                                                           │
│  4 层产出，逐层递进：                                                │
│  ① NL 步骤        → 可读、可理解（已有）                            │
│  ② IntentHint     → 跳过 LLM 推断，极速路由（通道1）                │
│  ③ selector_hint  → 热更新 semantic_snapshot，增强 fast-path（通道2）│
│  ④ action_pattern → 注册新 builder，解决 CapabilityGap（通道3）     │
│                                                                     │
│  一句话：录制从"case 创建工具"升级为"平台智能学习入口"               │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘`;

// 9. Recording 3 通道反哺架构图
const RECORDING_3CHANNELS_DIAGRAM = `┌─ 录制 3 通道反哺架构（喂给 ActionCodegen，不绕过）──────────────────┐
│                                                                     │
│  ─── 录制阶段（教练带一遍，live）────────────────────────────────    │
│  浏览器操作 → JS 监听器采集 20+ 字段特征 → NLConverter               │
│    ├─ Tier 1: LLM 转换 → NL 步骤                                    │
│    ├─ Tier 2: 规则引擎 → IntentHint JSON（通道1）                   │
│    ├─ Tier 3: selector_hint 提取（通道2）                           │
│    └─ Tier 4: action_pattern 提取（通道3，仅 Gap 存在时）           │
│                                                                     │
│  ─── 存储阶段（异步落库，3 通道分流）─────────────────────────      │
│  OrchestratorStepExecutor（录制完成后）                              │
│    ├─ TestStepComplete ← NL 步骤 + IntentHintJson                   │
│    ├─ 通道1: SemanticCacheEntity ← (Project, Context, Action)       │
│    ├─ 通道2: {project}.recording.gen.yaml ← semantic_snapshot 更新   │
│    └─ 通道3: CapabilityGapEntity ← LearnedSelector + LearnedBuilder │
│                                                                     │
│  ─── 重放阶段（未来 run，3 通道协同加速）─────────────────────      │
│  OrchestratorToolRouter（路由前）                                    │
│    ├─ 通道1: SemanticCacheLookup → 命中跳过 LLM intent 推断         │
│    ↓                                                                 │
│  structured_intent_executor(intent_json)  ← IntentHint 直接喂入      │
│    ├─ effective_project 识别                                         │
│    ├─ action_codegen_build                                           │
│    │   ├─ 通道3: get_action_builder → 有录制注册的 builder          │
│    │   └─ builder 生成 sample_code（HEADER + helpers + probe）      │
│    ├─ build_*_executor_sample_code                                   │
│    │   ├─ 替换 __INTENT_JSON__                                      │
│    │   ├─ 通道2: get_semantic_snapshot → 三层 merge                 │
│    │   │   recording.gen.yaml > {project}.yaml > {project}.gen.yaml │
│    │   └─ 替换 __SEMANTIC_SNAPSHOT_JSON__                           │
│    └─ page.evaluate(sample_code)                                    │
│        ├─ fast-path hit（录制 selector）→ 1.5s                      │
│        └─ fallback cascade → 9s                                     │
│                                                                     │
│  关键原则：录制不产出"裸脚本"，产出结构化数据喂给 ActionCodegen      │
│           保持执行链路一致性（HEADER + helpers + probe 不丢）        │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘`;

// 10. 冷热打通示意图
const RECORDING_COLD_HOT_DIAGRAM = `┌─ 冷热打通：probe（冷启动）vs 录制（热更新）─────────────────────────┐
│                                                                     │
│  冷启动（NewProjectOnline Step ③）     热更新（录制）                │
│  ┌─────────────────────────────┐       ┌─────────────────────────┐  │
│  │ probe 脚本爬取 DOM          │       │ 用户实际操作            │  │
│  │ 一次性、静态                │       │ 每次录制、live           │  │
│  │ 产出 {project}.gen.yaml     │       │ 产出 recording.gen.yaml  │  │
│  │ DOM 变了就不准              │       │ 永远是最新成功操作       │  │
│  │ probe 可能漏检动态元素      │       │ 用户操作一定成功         │  │
│  │ 实时性差                    │       │ 更 live                  │  │
│  └─────────────────────────────┘       └─────────────────────────┘  │
│            ↓                                     ↓                  │
│            └──────── config_loader ─────────────┘                  │
│                     三层 deep-merge                                 │
│                                                                     │
│  优先级：recording.gen.yaml > {project}.yaml > {project}.gen.yaml   │
│  （录制是 ground truth，优先级最高；probe 最低）                     │
│                                                                     │
│  ─── 冷热一致性检查（§10.1）─────────────────────────────────       │
│  录制时对比：用户操作的元素 vs probe 给的 selector                   │
│    ├─ 匹配 → probe selector 仍有效                                  │
│    ├─ 不匹配 → 标记 probe selector 为 stale                         │
│    │           用录制 selector 覆盖到 recording.gen.yaml             │
│    │           _audit_trail 记录替换历史（可追溯）                  │
│    └─ 新增 → recording.gen.yaml 增加新 selector                     │
│                                                                     │
│  价值：录制每次都校验 probe 数据，过时 selector 当天发现并修正       │
│        不用等 case 失败才发现                                        │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘`;

// 11. recording.gen.yaml 示例
const RECORDING_GEN_YAML_SAMPLE = `# config/scan_profiles/oneforma.recording.gen.yaml
# 自动生成，由录制产出，优先级最高（recording > manual > probe）
# do_not_edit: true

semantic_snapshot:
  form:
    container: .el-form
    input_field: .el-input__inner
    item_label: .el-form-item__label
  button:
    container: .el-button
  menu:
    submenu_title: .ofmain-dropdown__default

# v2.1 新增：行为参数反哺（behavior-level feedback）
behavior_params:
  # 录制观察到的实际耗时（取 P50，避免极端值）
  observed_timeouts:
    form_submit: 8000       # 录制 5 次，P50=8s（template 硬编码 10s，可下调）
    page_navigation: 3000   # 录制 5 次，P50=3s
    element_appear: 1500    # 录制 5 次，P50=1.5s

  # 录制观察到的 popup selector（用户手动关闭的）
  popup_dismiss_selectors:
    - .el-dialog:visible          # probe 已检测
    - .custom-confirm-popup       # 录制新发现（probe 没检测到）
    - .ofmain-toast:visible       # 录制新发现

  # 录制统计的 _locate_input priority 命中频率（用于建议 template 重构）
  input_priority_hits:
    label_for: 12          # Priority 1 命中 12 次（保持）
    aria_labelledby: 3     # Priority 2 命中 3 次（保持）
    placeholder: 1         # Priority 3 命中 1 次（保持）
    ant_form_item_label: 0 # Priority 4 命中 0 次（candidate for removal）
    fallback: 0            # Priority 7 命中 0 次

_recording_meta:
  auto_generated: true
  source: interactive_recorder
  last_updated: 2026-07-07T12:00:00Z
  recorded_step_count: 5
  do_not_edit: true
  merge_strategy: recording.gen.yaml (录制) deep-merged with .yaml (manual) + .gen.yaml (probe); recording wins

_audit_trail:
  - field: form.container
    old_value: .ant-form        # probe 给的（已过时）
    new_value: .el-form          # 录制观察到的
    replaced_at: 2026-07-07T12:00:00Z
    reason: user_clicked_element_match
  - field: button.dismiss_popup
    old_value: null             # probe 没检测到
    new_value: .custom-popup
    replaced_at: 2026-07-07T12:01:00Z
    reason: user_manually_dismissed`;

// 12. Sample Recording 步骤图（Step ④）
const RECORDING_SAMPLE_STEP_DIAGRAM = `┌─ Step ④ Sample Recording（冷启动种子，5 分钟）──────────────────────┐
│                                                                     │
│  时机：Probe（③）之后、Wire Fast-Path（⑤）之前                      │
│  角色：User（PM 或 BA，5 分钟）                                      │
│                                                                     │
│  ─── 操作流程 ─────────────────────────────────────────────────     │
│  1. 系统提示："请录制 1-2 个典型操作（如 login、create entity）"     │
│  2. 用户在浏览器里操作（填表单、点按钮、导航菜单）                    │
│  3. 录制 JS 监听器采集 20+ 字段特征（ground truth）                  │
│  4. NLConverter 产出 4 层数据：                                      │
│     ├─ NL 步骤 → TestStepComplete                                  │
│     ├─ IntentHint → SemanticCache（通道1）                         │
│     ├─ selector_hint → recording.gen.yaml（通道2）                 │
│     └─ action_pattern → RecordingBasedBuilder（通道3）            │
│  5. 自动写入 {project}.recording.gen.yaml（初始种子）                │
│                                                                     │
│  ─── 价值 ─────────────────────────────────────────────────        │
│  ✓ 冷启动不再完全依赖 probe                                          │
│  ✓ 录制补齐 probe 漏检的 selector（如动态加载的 modal form）         │
│  ✓ 用户"教练带一遍"作为新项目接入的标准动作                          │
│  ✓ recording.gen.yaml 从第一天就有数据（不用等 case 失败才积累）     │
│  ✓ 冷热一致性检查从第一天就生效（Sample Recording 时即校验 probe）   │
│  ✓ Wire Fast-Path（⑤）时 config_loader 三层 merge 已有 recording 数据│
│                                                                     │
│  ─── 复用现有录制器 ─────────────────────────────────────────      │
│  复用 Interactive Case Recorder 的浏览器侧 JS 监听器                 │
│  通过 page.expose_function + CDP 通道注入 JS（不受 CSP 影响）        │
│  不重新实现录制逻辑，只复用                                          │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘`;

// 13. 教练模式工作流（failure-triggered recording）
const RECORDING_COACH_FLOW_DIAGRAM = `┌─ 教练模式工作流（失败触发的录制）────────────────────────────────────┐
│                                                                     │
│  场景：case 执行中某步骤失败                                         │
│                                                                     │
│  1. Step N 执行失败                                                  │
│     └─ OrchestratorStepExecutor 调 NotifyCasePausedAsync             │
│        triggerType=Failure                                          │
│        RunStatus → Recording                                        │
│                                                                     │
│  2. 前端弹窗显示"Step N 失败，请录制正确操作"                        │
│     └─ 用户看到失败原因 + 当前页面状态                               │
│                                                                     │
│  3. 用户手动操作一遍（教练带一遍）                                    │
│     ├─ 点击正确的按钮                                               │
│     ├─ 填写正确的表单                                               │
│     └─ 导航到正确页面                                               │
│     录制 JS 监听器全程采集                                           │
│                                                                     │
│  4. 用户点"完成录制"                                                 │
│     └─ stop_recording → NLConverter 产出 4 层数据                   │
│        ├─ NL 步骤插入 TestStepComplete（失败步骤之后）              │
│        ├─ IntentHint → SemanticCache（通道1）                       │
│        ├─ selector_hint → recording.gen.yaml（通道2）               │
│        └─ action_pattern → 注册新 builder（通道3，解决 Gap）        │
│                                                                     │
│  5. 系统继续执行 case（从录制步骤之后）                               │
│     └─ 后续步骤可以用录制学到的 IntentHint + selector               │
│                                                                     │
│  6. 下次重跑该 case                                                  │
│     ├─ Step N 用 SemanticCache 命中 IntentHint（跳过 LLM）          │
│     ├─ fast-path 用录制 selector（1.5s 而非 9s）                    │
│     └─ 如果是 Gap 步骤，用 RecordingBasedBuilder 生成 sample_code   │
│                                                                     │
│  一句话：教练一次，复用 10+ 次（同项目内）                           │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘`;

// ─── Data: 17 probed pages ────────────────────────────────────────────
const PROBED_PAGES = [
  { key: '1', module: 'PROJECT',      page: 'dashboard',                 url: '/webapp/pm/dashboardPage',       hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '2', module: 'PROJECT',      page: 'projects',                  url: '/webapp/pm/',                    hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '3', module: 'RECRUITMENT',  page: 'jobs',                      url: '/webapp/rm/',                    hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '4', module: 'RECRUITMENT',  page: 'applicants',                url: '/webapp/rm/applicants',          hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '5', module: 'RECRUITMENT',  page: 'certifications',            url: '/webapp/rm/certifications',      hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '6', module: 'RECRUITMENT',  page: 'manual_grading',            url: '/webapp/rm/manual-grading-sme',  hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '7', module: 'RECRUITMENT',  page: 'manual_grading_assignment', url: '/webapp/rm/manual-grading-assignment', hasTable: true, hasForm: true, status: 'captured' },
  { key: '8', module: 'RECRUITMENT',  page: 'question_bank',             url: '/webapp/rm/questionsBank',       hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '9', module: 'RECRUITMENT',  page: 'surveys',                   url: '/webapp/rm/survey',              hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '10', module: 'RECRUITMENT', page: 'resources',                 url: '/webapp/rm/vendor',              hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '11', module: 'RECRUITMENT', page: 'service_management',        url: '/webapp/rm/serviceOffering',     hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '12', module: 'PAYMENTS',    page: 'payments',                  url: '/webapp/pym/',                   hasTable: false, hasForm: true,  status: 'captured' },
  { key: '13', module: 'ADMIN',       page: 'groups_and_roles',          url: '/webapp/um/groupsAndRoles',      hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '14', module: 'ADMIN',       page: 'users',                     url: '/webapp/um/users',               hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '15', module: 'ADMIN',       page: 'template_management',       url: '/webapp/um/template-management', hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '16', module: 'ADMIN',       page: 'whitelist',                 url: '/webapp/um/whitelist',           hasTable: true,  hasForm: true,  status: 'captured' },
  { key: '17', module: 'TASKS',       page: 'tasks',                     url: '/webapp/emt/',                   hasTable: false, hasForm: true,  status: 'captured' },
];

// ─── File structure map ───────────────────────────────────────────────
const FILE_STRUCTURE = `CN_Digital_AITesting_MCPPlaywrightCMP/          ← MCP Server root
│
├── config/scan_profiles/                          ★ Project config
│   ├── oneforma.yaml          (manual, curated by PO/BA)
│   ├── oneforma.gen.yaml      (auto, generated by probe)
│   ├── wcx.yaml               (WCX project)
│   └── flow.yaml              (Flow project)
│
├── scripts/probes/                                ★ Probe scripts
│   ├── probe_lib.py           (shared library, 80% reuse)
│   ├── probe_oneforma_auto.py (OneForma thin shell, 17 pages)
│   ├── probe_wcx_semantic.py  (WCX thin shell)
│   └── probe_flow_semantic.py (Flow thin shell)
│
├── src/mcp_server/                                ★ MCP routing layer
│   ├── nl_tools_registry.py   (effective_project → executor dispatch)
│   ├── config_loader.py       (get_semantic_snapshot: yaml + DB merge)
│   └── action_codegen.py      (sub-action routing + fallback builder)
│
├── src/mcp_server/projects/oneforma/              ★ OneForma executors
│   ├── form_executor.py       (build_oneforma_form_executor_sample_code)
│   ├── table_executor.py
│   ├── page_executor.py
│   ├── modal_executor.py
│   └── templates/
│       ├── form_template.py.tpl    (has __SEMANTIC_SNAPSHOT_JSON__)
│       ├── table_template.py.tpl
│       ├── page_template.py.tpl
│       └── modal_template.py.tpl
│
└── src/playwright_server/
    ├── login/
    │   ├── __init__.py        (LoginRouter: domain → strategy)
    │   └── oneforma_login.py  (OneFormaLoginStrategy)
    └── project_handlers/
        └── oneforma_handler.py (popup/noise filtering)`;

// ─── 7-step onboarding checklist ─────────────────────────────────────
const ONBOARDING_STEPS = [
  {
    step: 1,
    title: 'Register Project URL',
    role: 'PM',
    icon: <GlobalOutlined />,
    color: '#1890ff',
    description: 'PM provides the target environment URL and an admin account. For OneForma: ch-stg-web.oneforma2.com (UAT) + test_superadmin@centific.com (SuperAdmin role — required to access all 5 modules).',
    deliverable: 'A reachable URL + admin credentials committed to AgentAccountSecret table.',
  },
  {
    step: 2,
    title: 'Configure Ontology',
    role: 'User',
    icon: <BranchesOutlined />,
    color: '#0891b2',
    description: 'NEW (v3, P1-E): 5-10 min user input → 1000+ correct cases. 4-section guided UI pre-filled from GET /api/ontology/infer (entity_hierarchy / entities / test_data_naming / core_flows). User only confirms or corrects inferred values; never starts from scratch. Skip option → degraded mode (inferred defaults, logs WARNING). 3 input modes: Inference+Confirm (recommended) / GUI Form / YAML File. Persists to config/scan_profiles/{project}.ontology.yaml.',
    deliverable: '{project}.ontology.yaml published. Stage 0 (ontology_analysis) now ANALYZES + GENERATES ontology (not just consumed downstream) and detects cross_object_flows for P50-P52 cross-object scenarios. Downstream stages (static_probe, case_generator, dry_run_audit, gap_aggregator, cluster_fix_dispatcher) consume ontology for precondition generation, naming conventions, and Pareto ranking.',
  },
  {
    step: 3,
    title: 'Configure Login Strategy',
    role: 'Dev',
    icon: <LoginOutlined />,
    color: '#52c41a',
    description: 'Verify LoginRouter routes the domain to OneFormaLoginStrategy. If a new domain, add a strategy entry. For OneForma the strategy already exists; only credentials may need updating. OTP (TOTP) auto-generated via pyotp from extensionSecret stored in DB.',
    deliverable: 'Browser auto-logs in via MCP login() call — no manual intervention.',
  },
  {
    step: 4,
    title: 'Probe 17 Pages for Semantic Definitions',
    role: 'Auto',
    icon: <ScanOutlined />,
    color: '#722ed1',
    description: 'Run probe_oneforma_auto.py --all. Script auto-logs in, visits each page, runs DOM_PROBE_JS to detect framework + form/table/menu/button selectors, merges results into oneforma.gen.yaml + writes 46 DB rows (AuditDomRecordEntity). Probe now reads ontology.entity_hierarchy (from Step 2) to mark parent-page guards as preconditions — e.g., "Select Suite first" guard becomes a precondition step, not a runtime surprise.',
    deliverable: 'oneforma.gen.yaml published + DB records (MergedToYaml=0 pending).',
  },
  {
    step: 5,
    title: 'Sample Recording (Coach the System)',
    role: 'User',
    icon: <VideoCameraOutlined />,
    color: '#eb2f96',
    description: 'NEW (v2): User records 1-2 typical operations (e.g., login + fill a form). The recorder captures 20+ element features (ground truth) via JS listeners. NLConverter produces 4 layers: NL steps + IntentHint + selector_hints + action_pattern. Selector hints are written to {project}.recording.gen.yaml (initial seed). Cold-hot consistency check runs immediately — stale probe selectors are flagged and replaced.',
    deliverable: '{project}.recording.gen.yaml published with seed selectors + behavior_params. SemanticCache populated with IntentHints for future runs.',
  },
  {
    step: 6,
    title: 'Wire Fast-Path into 4 Templates',
    role: 'Dev',
    icon: <ThunderboltOutlined />,
    color: '#fa8c16',
    description: 'Each template (.py.tpl) gets two additions: (a) Line 3 — _semantic_snapshot = _json.loads(\'__SEMANTIC_SNAPSHOT_JSON__\'), (b) inside _locate_form()/_locate_table()/_locate_button()/_locate_modal() — a FAST-PATH block that tries snapshot selector first. Each executor (.py) loads snapshot via get_semantic_snapshot(project) — now 3-layer merge (recording > manual > probe) — and substitutes the placeholder. Original fallback cascade preserved (100% backward compatible). Pre-sediment stage now auto-runs after case import, populating CapabilityLearned with Source="harness_pre_sediment" and Confidence=0.7 — this enables FastPath to hit on the first run (0 LLM calls).',
    deliverable: '4 templates + 4 executors wired. Verify with: build_oneforma_form_executor_sample_code(intent) — output must NOT contain __SEMANTIC_SNAPSHOT_JSON__ (placeholder replaced).',
  },
  {
    step: 7,
    title: 'Smoke Run & Ship',
    role: 'QA',
    icon: <PlayCircleOutlined />,
    color: '#13c2c2',
    description: 'Restart MCP Server (python main.py). Trigger a Run from start on a simple OneForma case. Watch MCP logs for "FAST-PATH" mentions and step pass/fail. Expected: each locator call ~1.5s (vs 9s before), and steps recorded in Step 5 hit SemanticCache (0 LLM calls). If a step fails, AutoHeal falls back to cascade — case still completes.',
    deliverable: 'First case passes end-to-end. Project ready for BA to author more cases.',
  },
];

// ─── Role matrix ─────────────────────────────────────────────────────
const ROLE_MATRIX = [
  { task: 'Provide URL + admin account',                   pm: true, ba1: false, ba2: false, dev: false },
  { task: 'Configure ontology (5-10 min, confirm inferred)', pm: false, ba1: true, ba2: true, dev: false },
  { task: 'Verify login strategy routing',                 pm: false, ba1: false, ba2: false, dev: true },
  { task: 'Run probe script (auto-login + 17 pages)',      pm: false, ba1: false, ba2: false, dev: true },
  { task: 'Review oneforma.gen.yaml output',               pm: true, ba1: true, ba2: true, dev: false },
  { task: 'Curate oneforma.yaml (operation_knowledge)',    pm: false, ba1: true, ba2: true, dev: false },
  { task: 'Sample Recording (coach 1-2 typical ops)',      pm: false, ba1: true, ba2: true, dev: false },
  { task: 'Review recording.gen.yaml seed output',         pm: true, ba1: true, ba2: true, dev: false },
  { task: 'Wire fast-path into 4 templates + executors',   pm: false, ba1: false, ba2: false, dev: true },
  { task: 'Restart MCP Server + smoke test',               pm: false, ba1: false, ba2: false, dev: true },
  { task: 'Author & run first test case',                  pm: false, ba1: true, ba2: true, dev: false },
  { task: 'Sign-off (case passes, 6x speedup confirmed)',  pm: true, ba1: false, ba2: false, dev: false },
];

// ─── FAQ ─────────────────────────────────────────────────────────────
const FAQ_ITEMS = [
  {
    q: 'What exactly is "fast-path"?',
    a: 'Fast-path is a priority-1 selector lookup that runs BEFORE the legacy cascade. Think of it like a VIP lane at airport security: if your project has a semantic_snapshot YAML, the locator tries ONE selector (the one probe verified works) and returns immediately. If that selector misses (rare, e.g. modal opened), it falls through to the original 6-layer cascade — so 100% backward compatible. Net effect: 9s → 1.5s per locator call.',
  },
  {
    q: 'What does "form_template connecting to fast-path" mean?',
    a: 'It means 3 things aligned: (1) form_template.py.tpl has a placeholder __SEMANTIC_SNAPSHOT_JSON__ on line 3, and a FAST-PATH block at the top of _locate_form(). (2) form_executor.py loads oneforma.yaml via get_semantic_snapshot() and substitutes the placeholder with real JSON. (3) At runtime, page.evaluate() executes the substituted code — _semantic_snapshot dict is in scope, _locate_form() reads it. If any of the 3 is missing, the fast-path silently skips and the cascade runs (no failure, just slower).',
  },
  {
    q: 'Are all 17 probed pages actually used?',
    a: 'YES, but not in a per-page manner. The probe crawls each of the 17 pages individually (per-page DOM detection), but the merge result (oneforma.gen.yaml) is a PROJECT-LEVEL single snapshot — one set of form/table/icon/menu/button selectors. All 17 pages CONTRIBUTE to verifying the framework (ElementUI + ofmain-*) is consistent across the project. Per-page differences (e.g. a page with a special form) are NOT preserved in the current architecture. Future enhancement: per-page semantic_snapshot keyed by PageUrl hash.',
  },
  {
    q: 'What if a page has a different form structure than .el-form?',
    a: 'Two safety nets: (1) fast-path tries snapshot selector first, but if is_visible(timeout=500) returns false, it falls through to the original 6-layer cascade which tries .ant-modal-content form, .ant-form, .el-form, page. (2) Manual override: edit oneforma.yaml (NOT .gen.yaml) to override any selector — runtime deep-merges, manual wins.',
  },
  {
    q: 'Why SuperAdmin account for probing?',
    a: 'OneForma has 5 modules (PROJECT, RECRUITMENT, PAYMENTS, ADMINISTRATION, TASKS) with role-based access. A regular user account only sees a subset; probe would miss pages and the snapshot would be incomplete. test_superadmin@centific.com (SuperAdmin) sees all 17 pages — snapshot covers the full app.',
  },
  {
    q: 'What happens if OneForma redesigns and .el-form becomes .el-form-v2?',
    a: 'Re-run probe (Step 4). It detects the new selector and updates oneforma.gen.yaml. Manual overrides in oneforma.yaml are preserved (manual wins on conflict). No code changes needed in templates or executors — they read YAML dynamically at runtime.',
  },
  {
    q: 'How long does the whole onboarding take?',
    a: 'For a project similar to OneForma (existing login strategy, ~17 pages): Step 1 (PM, 5 min) + Step 2 Ontology (User, 5-10 min, 3-5 min if docs uploaded) + Step 3 (Dev, 10 min) + Step 4 Probe (Auto, 5 min) + Step 5 Sample Recording (User, 5 min) + Step 6 (Dev, 15 min) + Step 7 (QA, 10 min) ≈ 55-60 minutes total. First-ever project (new login strategy): add ~30 min for strategy implementation. Step 2 Ontology is one-time per project (reused forever on subsequent pipeline runs). Step 5 Sample Recording is optional but highly recommended — it seeds recording.gen.yaml with ground-truth selectors on day 1.',
  },
  {
    q: 'What is "coach the system" (教练带一遍)?',
    a: 'It means the user manually performs a correct operation once, and the system learns from it. When a case step fails, the user can pause, record the correct operation (click the right button, fill the right form), and the system learns: (1) IntentHint — skip LLM intent inference next time; (2) selector_hint — update recording.gen.yaml for fast-path; (3) action_pattern — register a new builder if there was a CapabilityGap. Next time the same case runs, 3 channels synergize: 0 LLM calls, 1.5s fast-path hit, builder registered. Coach once, reuse 10+ times.',
  },
  {
    q: 'How does recording.gen.yaml differ from probe\'s .gen.yaml?',
    a: 'Probe\'s {project}.gen.yaml is COLD-START: static, one-time, may miss dynamic elements (lazy-loaded modals, dynamic forms). Recording\'s {project}.recording.gen.yaml is HOT-UPDATE: live, ground truth, always the latest successful operation. Config_loader 3-layer deep-merge: recording.gen.yaml (highest) > {project}.yaml (manual) > {project}.gen.yaml (probe, lowest). Recording wins because it\'s ground truth. If recording.gen.yaml is absent, config_loader falls back to probe — 100% backward compatible.',
  },
  {
    q: 'What happens if I skip Step 5 Sample Recording?',
    a: 'The project still works — Sample Recording is optional. You\'ll rely purely on probe\'s .gen.yaml (cold-start). But you lose: (1) ground-truth selectors from day 1; (2) behavior_params (observed timeouts, popup selectors that probe missed); (3) cold-hot consistency check (stale probe selectors won\'t be detected until a case fails); (4) SemanticCache seeding (first runs will call LLM 2x per step instead of 0). Recording will still happen organically when cases fail (coach mode), but you start with a colder system. Recommended: spend the 5 minutes.',
  },
  {
    q: 'What is behavior_params (v2.1) and why does it matter?',
    a: 'behavior_params is a new section in recording.gen.yaml (v2.1) that captures EXECUTOR BEHAVIOR, not just selectors. For example: _wait_for_form_submit has a hardcoded timeout=10000ms — but recording observed the actual submit takes 8s, so behavior_params.observed_timeouts.form_submit=8000 overrides it. _dismiss_popups has a hardcoded dialog_selectors list — but recording observed the user manually closing a .custom-popup that probe didn\'t detect, so it\'s added to behavior_params.popup_dismiss_selectors. This is the deeper dimension of "polishing executor + templates": recording doesn\'t just teach "which element to click", it teaches "how the click succeeds" (timing, popups, navigation).',
  },
  {
    q: 'How to onboard a new project quickly?',
    a: 'Run the harness pipeline: python -m semantic_harness._90_pipeline.run_pipeline --project your_project --api-base http://localhost:5001 --env-id your_env_id. The pipeline analyzes ontology, probes pages, extracts intents, finalizes semantic layer, generates scenario-routed cases (including cross-object), performs DNA handshake, audits, and imports to DB. See Testing Coworker case study (Tab 6) for a real example where 16 pages with runtime test_points and 524 cases (2026-08-06 snapshot) auto-generated with zero manual writing.',
  },
];

// ─── Convergence Points (Two-Timeline Knowledge Consistency) ─────────
// Per 初心: harness pipeline (build time) and execution process (run time)
// are TWO DIFFERENT TIMELINES. Knowledge at each semantic layer MUST be
// consistent across timelines — otherwise harness validation cannot
// represent execution outcomes.
//
// The Four Convergence Points (CP1-CP4) are the layers where harness-side
// knowledge and execution-side knowledge MUST match. CP1 (LLM judgment ↔
// harness generation) is the most critical — if the prompts/templates the
// LLM uses at execution time diverge from what the harness assumed at
// generation time, intent_hint will be wrong even if the harness was right.
//
// CONVERGENCE_DISCOVERIES is an extensible array: append dated entries as
// new cross-timeline inconsistencies are discovered. This keeps the section
// growing over time so we "共通的收敛前行" (converge and move forward together).
const CONVERGENCE_POINTS: Array<{
  cp: string;
  group: 'core' | 'extended';
  title: string;
  harnessPrepares: string;
  executionSediments: string;
  whereTheyMeet: string;
  status: 'guarded' | 'unverified';
  statusLabel: string;
}> = [
  // ── Core Four (schema-level) — the data structure that flows between timelines ──
  {
    cp: 'CP1',
    group: 'core',
    title: 'intent_hint schema — LLM judgment ↔ harness generation',
    harnessPrepares: 'intent_hints.json (29 pages) + scenario_templates._step() schema (action/target/semantic_locator/container_anchor)',
    executionSediments: '01-StandardizeTestSteps-System.txt prompt + LLM re-generates intent_hint; intent_models.py Pydantic schema enforces field contract (extra="forbid")',
    whereTheyMeet: 'The LLM prompt-documented schema MUST match the harness generation schema. Step 4.8 regression test guards this — run it after ANY prompt or schema change.',
    status: 'guarded',
    statusLabel: '✅ Guarded by Step 4.8 regression test',
  },
  {
    cp: 'CP2',
    group: 'core',
    title: 'snapshot labels — harness probe ↔ execution audit_dom',
    harnessPrepares: 'test_points.json (16 pages) — runtime DOM census probes element labels (e.g., "Test Case Library")',
    executionSediments: 'audit_dom runtime probe captures element labels at failure time; FastPath gates on label + container_anchor.heading match',
    whereTheyMeet: 'Harness-probed labels MUST match what audit_dom sees at execution time. If harness probes "Test Case Library" but audit_dom sees "TestCase Library", FastPath match fails → degrades to LLM Router. FIXED: mock_runner build_virtual_dom now merges supplementary labels (148 test_points labels + nav_menu labels + pagination buttons) so dry_run finds them. Pipeline-verified: 511/529 passed (was 384/529 before fix).',
    status: 'guarded',
    statusLabel: '✅ FIXED — supplementary labels merged, 511/529 pipeline-verified',
  },
  {
    cp: 'CP3',
    group: 'core',
    title: 'template capability — harness assumed ↔ execution MCP templates',
    harnessPrepares: 'case_generator assumes template capabilities (form supports fill/clear/verify; page supports click/verify; table supports sort/filter; modal supports open/close)',
    executionSediments: 'MCP server loads 4 templates: form_template.py.tpl + page_template.py.tpl + table_template.py.tpl + modal_template.py.tpl (not 2/4 as previously stated)',
    whereTheyMeet: 'Audited: 4/4 templates exist. All harness action verbs covered. clear routing risk is non-issue: DNA handshake _infer_action_from_text overrides clear→fill based on step text "Fill ... into..." (dna_handshake.py L155-156, L491-494). No GAPS, no MISMATCH.',
    status: 'guarded',
    statusLabel: '✅ CONVERGENT — 4/4 templates audited, all verbs covered, clear→fill override confirmed',
  },
  {
    cp: 'CP4',
    group: 'core',
    title: 'script_builder logic — harness dry_run ↔ execution real',
    harnessPrepares: 'dry_run script_builder.py L377 calls action_codegen.build_sample_code() — SAME function as execution (byte-identical by design, L288-289)',
    executionSediments: 'MCP server action_codegen.build_sample_code() generates Playwright scripts and executes in real browser',
    whereTheyMeet: 'Stage 1 (action inference): DNA handshake _infer_action_from_text converges with Standardize LLM for harness-generated steps (all start with standard verbs). Stage 2 (script building): byte-identical — both call action_codegen.build_sample_code. Stage 3 (DOM validation): CP9 design boundary (mock vs real DOM), NOT CP4.',
    status: 'guarded',
    statusLabel: '✅ CONVERGENT — Stage 1+2 shared logic, Stage 3 is CP9 territory',
  },
  // ── Extended Five (process/logic-level) — discovered by full execution review ──
  // Each CP shows "怎么准备 (harness prepares) ↔ 怎么沉淀 (execution sediments) ↔ 那里等你 (where they meet)"
  {
    cp: 'CP5',
    group: 'extended',
    title: 'variable contract — parameter/contractType + cross-step injection',
    harnessPrepares: 'scenario_templates._step() declares parameter/contractType fields for fill-step Out variables (e.g., parameter=AutoTest-{timestamp}, contractType=1); case_generator_v2 uses {prefix-{timestamp}} for unique values',
    executionSediments: '01-StandardizeTestSteps-System.txt L98-121 output schema is step_no/action/expectation/intent_hint — DROPS parameter/contractType; CrossStepStateCoordinator.InjectRowMatchValuesForDelete + B10 fix excludes search/filter-labeled fill steps from cross-step injection',
    whereTheyMeet: 'parameter/contractType must survive standardization OR execution must detect {timestamp} from action text as fallback. Harness MUST know about B10 search/filter exclusion — if it produces a fill step with label "search" expecting propagation to a later verify, B10 silently drops it. FIXED: PreserveRecorderFieldsThroughStandardization now re-injects parameter/contractType that LLM drops.',
    status: 'guarded',
    statusLabel: '✅ FIXED — PreserveRecorderFields extended + unit test added',
  },
  {
    cp: 'CP6',
    group: 'extended',
    title: 'step numbering stability — harness N steps ↔ execution LLM merge/add',
    harnessPrepares: 'scenario_templates._step() produces N sequential steps with stable step_no (1, 2, 3, ...); recorded_locator/container_anchor attached per step_no',
    executionSediments: '01-StandardizeTestSteps-System.txt L38-89 instructs LLM: "output step count >= original" and "merge/add verify steps"; PreserveRecorderFieldsThroughStandardization (OrchestratorEngine.cs L1227-1235) maps recorded_locator by step_no match',
    whereTheyMeet: 'If LLM merges step 3+4 into step 3, step 5+6 shift to 4+5, and recorded_locator maps to the WRONG step. Harness step_no MUST be stable through standardization, OR PreserveRecorderFieldsThroughStandardization must use a more robust matching key (e.g., action text similarity). VERIFIED: Standardize prompt (L72-89) explicitly forbids merge/skip/delete — only allows adding verify steps. step_no stays stable.',
    status: 'guarded',
    statusLabel: '✅ Guarded by Standardize prompt rule (no merge/skip/delete)',
  },
  {
    cp: 'CP7',
    group: 'extended',
    title: 'FastPath cache provenance — harness test_points ↔ execution CapabilityLearned',
    harnessPrepares: 'test_points.json (16 pages) has element data; dry_run_engine may assume FastPath will hit because the element exists in test_points',
    executionSediments: 'OrchestratorStepExecutor.cs L2794-2933 FastPath queries CapabilityLearnedBll by project/context/action/targetType + TemplateHash; cache built from EXECUTION traces via capability_learned_writer.py, NOT from harness data',
    whereTheyMeet: 'New projects start with ZERO CapabilityLearned rows — FastPath is empty → all steps degrade to LLM Router. dry_run MUST NOT assume FastPath hits for a new project. FastPath only populates after recording or successful execution. VERIFIED: dry_run_engine.py L29-30 explicitly documents it does NOT do intent lookup or query CapabilityLearned. No divergence.',
    status: 'guarded',
    statusLabel: '✅ No divergence — dry_run does not assume FastPath',
  },
  {
    cp: 'CP8',
    group: 'extended',
    title: 'verify operator coverage — harness operators ↔ execution verify_runtime',
    harnessPrepares: 'case_generator_v2 + case_matrix_generators produce verify steps with operators (equals, contains, count, visible, etc.); _real_verify_label ensures labels exist but does NOT validate operator support',
    executionSediments: 'verify_runtime.py.tpl L75-128 _compare supports string ops (equals/not_equals/contains/regex/contains_all/contains_any); L130-163 _compare_numeric supports numeric ops (gt/gte/lt/lte/between); verify_intent.py L12-67 lists count as assertion type but _compare has no explicit count path',
    whereTheyMeet: 'Harness-produced verify operators MUST be covered by execution verify_runtime._compare. If harness produces "Verify count = 5" but runtime _compare has no count branch, verify may fail or mis-parse. VERIFIED: count assertion branch exists at verify_runtime.py.tpl L5265-5296 with full implementation (search elements, count visible, compare_numeric, capture value). Fully wired.',
    status: 'guarded',
    statusLabel: '✅ Already wired — count branch at verify_runtime.py.tpl L5265',
  },
  {
    cp: 'CP9',
    group: 'extended',
    title: 'L1Verify verdict contract — harness dry_run mock ↔ execution root_cause',
    harnessPrepares: 'dry_run_engine.py L1-45 is a pure mock runner on virtual DOM; explicitly CANNOT catch: animations, real DOM visibility, server-side validation, SPA race conditions; validates "can generate", not "can execute"',
    executionSediments: 'l1_verdict_engine.py produces root_cause verdicts (INPUT_REJECTED, MODAL_NOT_OPENED, MODAL_NOT_OPENED_ZERO_EFFECT, NAV_NOT_TRIGGERED, WIZARD_STUCK, etc.) based on runtime signals (DOM delta, no_effect, modal_disappeared) that dry_run cannot produce',
    whereTheyMeet: 'dry_run pass ≠ execution pass. A case may pass dry_run (script generates) but fail at L1Verify (root_cause = INPUT_REJECTED because element is disabled). This is the deepest convergence gap. ACCEPTED AS DESIGN BOUNDARY: dry_run is necessary-but-insufficient by design. Making it deeper would require a real browser (over-engineering). dry_run_engine.py L32-45 explicitly documents its limitations.',
    status: 'unverified',
    statusLabel: '⚠️ Design boundary — dry_run is necessary-but-insufficient by design',
  },
];

// Extensible log of cross-timeline discoveries. Append new findings here.
// Format: { date, cp, finding, rootCause, fix, status }
// As we discover new inconsistencies between harness-side and execution-side
// knowledge, we log them here so the team can track convergence over time.
const CONVERGENCE_DISCOVERIES: Array<{
  date: string;
  cp: string;
  finding: string;
  rootCause: string;
  fix: string;
  status: 'open' | 'fixed' | 'investigating';
}> = [
  {
    date: '2026-08-06',
    cp: 'CP5',
    finding: 'parameter/contractType fields declared by harness scenario_templates._step() were DROPPED by Standardize LLM — prompt schema only includes step_no/action/expectation/intent_hint',
    rootCause: 'PreserveRecorderFieldsThroughStandardization only restored record_intenthint/recorded_locator/container_anchor, not parameter/contractType',
    fix: 'Extended PreserveRecorderFieldsThroughStandardization (OrchestratorEngine.cs) to also extract and re-inject parameter/contractType. Pipeline run confirmed: 239 steps with parameter, 2550 steps with contractType in 529 generated cases',
    status: 'fixed',
  },
  {
    date: '2026-08-06',
    cp: 'CP6',
    finding: 'Verified in pipeline run: all 529 generated cases have sequential step_no (1, 2, 3, ...) — Standardize prompt L72-89 forbids merge/skip/delete',
    rootCause: 'No divergence found — prompt rule is correctly enforced',
    fix: 'No fix needed. PreserveRecorderFieldsThroughStandardization matches by step_no which stays stable',
    status: 'fixed',
  },
  {
    date: '2026-08-06',
    cp: 'CP8',
    finding: 'Verified in pipeline run: verify steps with count/text/visible operators present in generated cases. count assertion branch exists at verify_runtime.py.tpl L5265-5296',
    rootCause: 'No divergence found — count operator is fully wired from intent layer through dispatch to runtime',
    fix: 'No fix needed. Full path: verify_intent.py L642-658 creates count assertions → verify_dispatch.py L82-116 routes → verify_runtime.py.tpl L5265-5296 executes',
    status: 'fixed',
  },
  {
    date: '2026-08-06',
    cp: 'CP2',
    finding: '145/529 cases failed dry_run with "target not in element_registry" — top failures: Test Case Library (20), > (15), Docs/CLI/TODO/Capability Insights (8 each), Automation (8)',
    rootCause: 'mock_runner build_virtual_dom only loaded element_registry labels. 148 labels in test_points.json (Test Case Library, Docs, CLI, TODO, Capability Insights, Automation) and pagination buttons (>) were not in element_registry',
    fix: 'Added _load_supplementary_elements() to mock_runner.py: loads nav_menu labels + all 148 test_points labels + pagination buttons. Merged into build_virtual_dom. Pipeline-verified: 511/529 passed (was 384/529), 510 imported (was 383)',
    status: 'fixed',
  },
];

// ─── Chained Locator cross-project common layer (NEW) ──────────────

// Architecture diagram: shared_ui_helpers.py.tpl layer
const CHAINED_LOCATOR_ARCH_DIAGRAM = `┌─ shared_ui_helpers.py.tpl (cross-project common layer) ──────────────┐
│                                                                       │
│  Location: src/mcp_server/shared_ui_helpers.py.tpl                   │
│  Loaded:  ONCE at module import (template_base.py L77-85)            │
│  Injected: ExecutorBase.build() prepends to every sample_code       │
│            (template_base.py L312-329 — before HEADER_BASE + action) │
│                                                                       │
│  ┌─ Layer 1: Shared helpers (auto-prepended to all executors) ─┐    │
│  │  _wait_for_content_ready           (skeleton/spinner wait)       │    │
│  │  _resolve_container_tags           (container_type -> HTML tags) │    │
│  │  _locate_control_in_container      (generic Chained Locator)    │    │
│  │  _locate_best_row_by_values        (row_match_values scoring)    │    │
│  │  _locate_button_in_row            (button inside matched row)   │    │
│  │  _locate_icon_button              (icon-only button by lucide)   │    │
│  │  _normalize_icon_name             (label -> lucide icon class)   │    │
│  └───────────────────────────────────────────────────────────────┘    │
│                                                                       │
│  ┌─ Layer 2: Project template (per-project override) ──────────┐   │
│  │  form_template.py.tpl / page_template.py.tpl                   │    │
│  │  - Defines project-specific helpers (e.g. _locate_card_row)    │    │
│  │  - Can OVERRIDE a shared helper by defining same name           │    │
│  │    (project's version appears LATER in spliced code -> shadows) │    │
│  └───────────────────────────────────────────────────────────────┘    │
│                                                                       │
│  ┌─ Layer 3: ExecutorBase (abstract base, template_base.py) ────┐   │
│  │  __init_subclass__: discovers helpers + compile-checks at load  │    │
│  │  build(action, intent):                                         │    │
│  │    sample_code = [SHARED_HELPERS_STR]   # Layer 1 (auto)       │    │
│  │                + [action helpers]        # Layer 2 (per-action) │    │
│  │                + HEADER_BASE             # imports + intent     │    │
│  │                + ACTION_BLOCK            # if _action == ...     │    │
│  │                + FALLBACK_BLOCK          # else fallback         │    │
│  └───────────────────────────────────────────────────────────────┘    │
│                                                                       │
└───────────────────────────────────────────────────────────────────────┘
        | consumed by ALL executors subclassing ExecutorBase
   centrifuge_pricing          oneforma / flow / ups          intune (page/form/modal)
   (page/form/table/modal)     (page/form/table/modal)        (table_executor is legacy —
   ✅ 4 executors wired        ✅ 12 executors wired           not yet on ExecutorBase)`;

// 6 action scenarios + 1 verify scenario summary
const CHAINED_LOCATOR_SCENARIOS = [
  { key: '1', scenario: 'Switch in Container',  convention: 'Toggle switch in [QA] container',       projects: 'oneforma/flow/ups', autoSupported: true },
  { key: '2', scenario: 'Radio in Fieldset',    convention: "Select 'M' radio in [Gender] fieldset", projects: 'oneforma/flow/ups', autoSupported: true },
  { key: '3', scenario: 'Checkbox in Fieldset', convention: 'Toggle checkbox in [Pref] fieldset',    projects: 'oneforma/flow/ups', autoSupported: true },
  { key: '4', scenario: 'Icon in Row',          convention: "Click 'edit' icon in [ORD-001] row",     projects: 'oneforma/flow/ups', autoSupported: true },
  { key: '5', scenario: 'Dropdown Option',     convention: "Select 'Active' in [Status] dropdown",   projects: 'oneforma/flow/ups', autoSupported: true },
  { key: '6', scenario: 'Stepper Step',        convention: 'Click step in [Shipping] stepper',        projects: 'oneforma/flow/ups', autoSupported: true },
  { key: '7', scenario: 'Table Cell (verify)', convention: 'Verify cell in [Price] column',          projects: 'oneforma/flow/ups', autoSupported: true },
];

// New project onboarding checklist
const NEW_PROJECT_CHECKLIST = [
  { key: '1', step: 1,   action: 'Create project folder: src/mcp_server/projects/{project}/', who: 'Dev', auto: false },
  { key: '2', step: 2,   action: 'Create form_executor.py + page_executor.py that SUBCLASS ExecutorBase (declare CONTEXT / SAMPLE_TEMPLATE / HELPER_NAMES / ACTION_BLOCKS / ACTION_HELPERS / FALLBACK_BLOCK, then call <Class>.register())', who: 'Dev', auto: false },
  { key: '3', step: 3,   action: 'shared_ui_helpers.py.tpl is AUTO-LOADED by ExecutorBase.build() (prepended to every sample_code). NO manual load needed — just call shared helpers (e.g. _locate_button_in_row) directly from ACTION_BLOCK.', who: 'Auto', auto: true },
  { key: '3.5', step: '3.5', action: 'If overriding a shared helper (defining same name in project template), add # OVERRIDDEN marker within 5 lines of def, citing one of 5 valid reasons (Framework diff / Behavioral diff / Domain-specific aliases / Different return shape / Different signature). See "V8 OVERRIDDEN Marker Convention" card below.', who: 'Dev', auto: false },
  { key: '4', step: 4,   action: '6 builders auto-register via _ALL_HELPERS AST discovery (no manual list)', who: 'Auto', auto: true },
  { key: '5', step: 5,   action: 'Create templates/form_template.py.tpl + page_template.py.tpl using standard structure (header imports + intent parse + if/elif _action branches + else fallback)', who: 'Dev', auto: false },
  { key: '6', step: 6,   action: 'BA authors test case using [] convention: "Toggle switch in [QA] container"', who: 'BA', auto: false },
  { key: '7', step: 7,   action: 'QA triggers run; LLM standardizes to intent_hint with container_anchor', who: 'QA', auto: false },
  { key: '8', step: 8,   action: 'MCP routes to structured_intent_executor -> ExecutorBase.build() prepends shared_ui_helpers -> ACTION_BLOCK calls shared helper -> chained locator', who: 'Auto', auto: true },
];

// NL syntax decision tree
const NL_STEP_DECISION_DIAGRAM = `┌─ How to write a Chained Locator NL step ─────────────────────────────┐
│                                                                       │
│  Question: Does the control have a label visible in DOM?              │
│                                                                       │
│  YES -> Use normal NL syntax                                          │
│        e.g., "Fill 'Job Title' input with 'Engineer'"                │
│        (label is enough; no chained locator needed)                  │
│                                                                       │
│  NO  -> Use Chained Locator convention:                               │
│        <Action> <control> in [heading] <container_type>                │
│                                                                       │
│        Example:                                                       │
│          Toggle switch in [QA duties surcharge] container             │
│          Select 'M' radio in [Gender] fieldset                        │
│          Click 'edit' icon in [ORD-001] row                           │
│                                                                       │
│  Which container_type?                                                │
│    container  -> unknown or default (try all HTML tags)              │
│    card       -> shadcn/Card UI card (div.rounded-lg.border)         │
│    section    -> semantic <section> block                            │
│    fieldset   -> radio/checkbox group with <legend>                  │
│    row        -> table row (<tr>)                                    │
│    column     -> table column (<th>/<td>)                            │
│                                                                       │
│  Full guide with DOM examples + NL syntax + locator output:           │
│    See "Tips" page (sidebar Docs menu -> Tips)                       │
│                                                                       │
└───────────────────────────────────────────────────────────────────────┘`;

/* ============================================================
 * Tab 10: AI-Assisted Onboarding (P7 + P8 + P9)
 * ------------------------------------------------------------
 * v6 Spec Phase P7/P8/P9 introduced three AI-accelerated artifacts:
 *   - helper_manifest.json (P7)  : auto-scans every .py.tpl template
 *     at MCP startup and catalogues helper definitions, references,
 *     duplicates, overrides, and dead code.
 *   - test_impact_map.json (P8)  : queries backend (CapabilityLearned +
 *     Project + TestCase) to map helper/template/four_tuple → case_ids
 *     that will be impacted by changes.
 *   - Helper Manifest page (P9)  : dev-time UI companion at
 *     /helper-manifest rendering the merged JSON with filter tabs,
 *     search, stats, and side-by-side override comparison.
 *
 * These artifacts let a brand-new project owner (PM/BA) discover what
 * already exists before writing any code — turning onboarding from
 * "read the codebase" into "read the dashboard".
 * ========================================================== */

// High-level view: where P7/P8/P9 sit in the onboarding pipeline.
const AI_ONBOARDING_OVERVIEW_DIAGRAM = `┌─ AI-Assisted Onboarding (v6 P7 + P8 + P9) ─────────────────────────┐
│                                                                       │
│  ┌─ P7: helper_manifest.json ──────────────────────────────────────┐ │
│  │ Auto-scan every loaded .py.tpl template at MCP startup.        │ │
│  │ Captures: helper name, type (ACTION/HELPER/REF),               │ │
│  │   defined_in (file:line), used_by (file:line),                 │ │
│  │   is_shared, is_overridden, is_orphan.                        │ │
│  │ Output: helper_manifest.json (dev-time artifact).             │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                       │
│  ┌─ P8: test_impact_map.json ──────────────────────────────────────┐ │
│  │ Query backend (CapabilityLearned + Project + TestCase tables).  │ │
│  │ Maps: helper_name | template_key | four_tuple                  │ │
│  │        -> [case_id, case_id, ...]                              │ │
│  │ Output: test_impact_map.json (dev-time artifact).               │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                       │
│  ┌─ P9: /helper-manifest page (Frontend) ─────────────────────────┐ │
│  │ Starlette endpoint on MCP port 8002:                           │ │
│  │   GET /api2/helper-manifest  -> merged { manifest, impact_map } │ │
│  │ Page features:                                                 │ │
│  │   - 4 stat cards (total / shared / overridden / orphan)         │ │
│  │   - Filter tabs (All / Shared / Overridden / Orphan)            │ │
│  │   - Search by helper name                                      │ │
│  │   - Project dropdown filter                                    │ │
│  │   - Expandable cards with code snippet + override reason       │ │
│  │   - Side-by-side override comparison                          │ │
│  │   - Orphan hint: "Consider generalizing"                      │ │
│  │   - Related cases list with chip display                       │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                       │
│  Cost to onboard a new project:                                       │
│    Before P7-P9: read every .py.tpl file to know what exists.        │
│    After  P7-P9: open /helper-manifest — 5 seconds, 100% coverage.   │
└───────────────────────────────────────────────────────────────────────┘`;

// Workflow: how a new PM/BA uses P7/P8/P9 to accelerate onboarding.
const AI_ONBOARDING_FLOW_DIAGRAM = `┌─ AI-Assisted Onboarding Workflow ──────────────────────────────────┐
│                                                                       │
│  Step 1: Discover (before writing code)                              │
│    PM opens  /helper-manifest                                        │
│    -> sees 223 helpers across 21 templates                            │
│    -> filters by Project dropdown = "oneforma"                       │
│    -> 18 helpers already exist (login, fill form, table filter, ...) │
│    -> Conclusion: 18 helpers reusable, 2 helpers to add.              │
│                                                                       │
│  Step 2: Decide (where to put new helper)                            │
│    PM sees an existing shared helper: "is_shared: true"               │
│      -> add new helper to shared_ui_helpers.py.tpl (cross-project)   │
│    PM sees an existing overridden helper: 2 versions side-by-side    │
│      -> read override reason, decide if project needs a 3rd version  │
│    PM sees an orphan helper (defined but never used)                 │
│      -> decide: delete? generalize? leave as-is?                     │
│                                                                       │
│  Step 3: Develop (write code with confidence)                        │
│    Dev creates new .py.tpl with new helper.                          │
│    MCP restart -> P7 auto-regenerates manifest -> new helper appears │
│    Dev verifies via /helper-manifest (no code reading needed).        │
│                                                                       │
│  Step 4: Impact Analysis (when modifying existing helper)           │
│    PM wants to refactor _locate_button_in_row.                       │
│    Open /helper-manifest -> click helper card -> "Related cases"     │
│    -> sees 14 case_ids impacted across 3 projects.                   │
│    -> plan regression: run those 14 cases before/after change.       │
│                                                                       │
│  Step 5: Sign-off (close the loop)                                  │
│    After onboarding:                                                  │
│      - helper_manifest.json diff shows new helpers added             │
│      - test_impact_map.json diff shows new case_id mappings          │
│      - PM/BA reviews diffs in PR for traceability                    │
└───────────────────────────────────────────────────────────────────────┘`;

// Concrete stats from the v6 P7-P9 implementation (real numbers, post-V7 closure).
const MANIFEST_STATS_TABLE = [
  { key: '1', metric: 'Total Helpers',     value: '223',  insight: 'Across 21 templates; auto-discovered via AST scan.' },
  { key: '2', metric: 'Shared Helpers',    value: '22',   insight: 'Cross-project reusable; candidates for shared_ui_helpers.py.tpl.' },
  { key: '3', metric: 'Overridden (def)',  value: '4',    insight: 'Manifest-tracked def-level overrides (has_override=true). Dict constants like _ICON_ALIASES are not tracked.' },
  { key: '4', metric: 'Orphan Helpers',    value: '4',    insight: 'Defined but never referenced; candidates for deletion or generalization.' },
  { key: '5', metric: 'Templates Scanned', value: '21',   insight: 'All loaded .py.tpl files in src/mcp_server/projects/.' },
  { key: '6', metric: 'Duplicate Helpers', value: '58',   insight: 'Post-V7 closure baseline. V8 will reduce this via cluster-by-cluster dedup.' },
  { key: '7', metric: 'Dead Code Entries', value: '4',    insight: 'Helpers with no incoming references — auto-flagged for review.' },
  { key: '8', metric: 'V7 Closure Date',   value: '2026-07-14', insight: 'V7 closed-loop (delete → LLM → re-sediment) shipped; V8 dedup roadmap started.' },
];

// Realistic onboarding scenarios enabled by P7-P9.
const AI_ONBOARDING_SCENARIOS = [
  {
    key: '1',
    persona: 'New PM',
    scenario: 'Just joined the team, first day on a new project',
    withoutP9: 'Read every .py.tpl file in src/mcp_server/projects/ to understand what helpers exist. Estimated 4-6 hours.',
    withP9: 'Open /helper-manifest, see 223 helpers in 5 seconds. Filter by project to see only relevant ones.',
    timeSaved: '4-6 hours -> 5 minutes',
  },
  {
    key: '2',
    persona: 'BA',
    scenario: 'Wants to refactor a shared helper to fix a bug',
    withoutP9: 'Search codebase for all call sites manually. Risk: miss a project that uses it.',
    withP9: 'Click helper card -> "Related cases" shows all 14 impacted case_ids across 3 projects.',
    timeSaved: '30 min search -> 10 sec lookup',
  },
  {
    key: '3',
    persona: 'Dev',
    scenario: 'Adding a new project (e.g., centrifuge_pricing)',
    withoutP9: 'Guess what to reuse; risk duplicating existing helper under a different name.',
    withP9: 'Filter by Project=centrifuge_pricing, see existing 18 helpers, know exactly what is already there.',
    timeSaved: 'Avoids 2-3 duplicate helpers per project',
  },
  {
    key: '4',
    persona: 'QA Lead',
    scenario: 'Planning regression suite after a helper change',
    withoutP9: 'Run all 100+ cases to be safe; wasted compute.',
    withP9: 'Run only the 14 cases listed in the impact map. Focused regression.',
    timeSaved: '85% reduction in regression scope',
  },
];

/* ============================================================
 * V7 Closure + V8 Cross-Project Template Dedup Roadmap
 * ------------------------------------------------------------
 * Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
 *
 * V7 (closed-loop delete) shipped 2026-07-14: FastPath failure
 * now immediately soft-deletes the CapabilityLearned record;
 * next run falls through to LLM routing → UpsertAsync re-sediments
 * on success → fast-path can hit again. (delete → LLM → re-sediment → re-hit)
 *
 * V8 (dedup roadmap) started 2026-07-14: 6-cluster phased plan
 * to reduce the 58 post-V7 duplicates. V8 only removes UNINTENTIONAL
 * duplicates (no `# OVERRIDDEN` marker). Cross-project reuse is
 * tracked in a separate future phase — V8 is dedup, not reuse.
 *
 * This section teaches:
 *   - OVERRIDDEN marker format (5 valid reasons / 4 invalid reasons)
 *   - Decision worked examples (3 scenarios A/B/C)
 *   - Step 3.5 in NEW_PROJECT_CHECKLIST: marker check
 * ========================================================== */

const V8_OVERRIDDEN_MARKER_FORMAT = `# OVERRIDDEN[(scope-tag)]: <one-line rationale>
#
# [optional multi-line explanation — MUST stay within 5 lines of def]
async def _click_with_spa_wait(locator, wait_navigation=False):
    ...

# Scanner rules:
#   1. Marker must be within 5 lines ABOVE a def/async def.
#   2. Rationale MUST cite one of 5 valid reason keywords.
#   3. Dict/module-level constants (e.g. _ICON_ALIASES) are NOT tracked.
#   4. Multi-line rationale is allowed but must fit the 5-line window.`;

const V8_OVERRIDDEN_VALID_REASONS = [
  { key: '1', reason: 'Framework difference', example: 'Fluent UI (.ms-Dialog) vs Ant Design (.ant-modal)', helper: '_modal_is_open (intune)' },
  { key: '2', reason: 'Behavioral difference', example: 'oneforma skips URL check; flow uses NVR pattern; centrifuge_pricing uses SIMPLER substring-match', helper: '_click_with_spa_wait (oneforma), _normalize_icon_name (centrifuge_pricing.table)' },
  { key: '3', reason: 'Domain-specific aliases', example: 'centrifuge_pricing table action labels (radix UI pushState)', helper: '_locate_input (centrifuge_pricing)' },
  { key: '4', reason: 'Different return shape', example: 'returns dict {ok, before, after, changed} for SPA nav vs bool only', helper: '_click_with_spa_wait (centrifuge_pricing.table + page)' },
  { key: '5', reason: 'Different signature', example: '1-param (locator only, no wait_navigation) vs 2-param', helper: '_modal_is_open (centrifuge_pricing.modal)' },
];

const V8_OVERRIDDEN_INVALID_REASONS = [
  { key: '1', reason: 'Forgot to dedup', why: 'Just delete the local definition and use the shared one.' },
  { key: '2', reason: 'Copy-pasted and didn\'t realize', why: 'If there is no real code diff, it is a duplicate. Dedup it.' },
  { key: '3', reason: 'Project-specific "business logic" but no code diff', why: 'If the code is identical, project specialization is not real. Dedup it.' },
  { key: '4', reason: 'Different logging only', why: 'Logging-only diff is not a behavioral difference. Dedup it.' },
];

// 3 decision worked examples — when to use shared / override / new helper.
const V8_DECISION_WORKED_EXAMPLES = [
  {
    key: 'A',
    scenario: 'New project needs to wait for a spinner to disappear before clicking',
    options: [
      { option: 'Use shared helper', verdict: 'CORRECT', explanation: '_wait_for_content_ready is already in shared_ui_helpers.py.tpl and handles all spinner variants. No new code needed.' },
      { option: 'Override with project-specific version', verdict: 'WRONG', explanation: 'Unless the project uses a non-standard spinner (e.g., custom WebGL loader), there is no real diff. This would be "Forgot to dedup".' },
      { option: 'Create new helper', verdict: 'WRONG', explanation: 'A new _wait_for_my_project_spinner duplicates existing logic. Bad.' },
    ],
  },
  {
    key: 'B',
    scenario: 'New project uses Fluent UI (.ms-Dialog) instead of Ant Design (.ant-modal)',
    options: [
      { option: 'Use shared helper', verdict: 'WRONG', explanation: 'Shared _modal_is_open targets .ant-modal. It will return false on Fluent UI modals — false negative.' },
      { option: 'Override with project-specific version', verdict: 'CORRECT', explanation: 'Framework difference — valid # OVERRIDDEN marker. Define _modal_is_open in the project template with .ms-Dialog selector. This is how intune does it.' },
      { option: 'Create new helper', verdict: 'WRONG', explanation: 'A new _modal_is_open_fluent duplicates the override pattern. The override mechanism exists for exactly this case.' },
    ],
  },
  {
    key: 'C',
    scenario: 'New project needs to upload a file via drag-and-drop, not click',
    options: [
      { option: 'Use shared helper', verdict: 'WRONG', explanation: 'No shared helper handles drag-and-drop file upload. _locate_button_in_row is click-only.' },
      { option: 'Override with project-specific version', verdict: 'WRONG', explanation: 'There is no shared version to override. Override is for changing existing behavior, not adding new behavior.' },
      { option: 'Create new helper', verdict: 'CORRECT', explanation: 'Create _drag_and_drop_file in the project template. If later other projects need it, promote to shared_ui_helpers.py.tpl.' },
    ],
  },
];

// V7 closure + V8/V9 roadmap summary shown as a callout Alert.
const V8_V7_CLOSURE_CALLOUT = `V7 (closed-loop delete, shipped 2026-07-14):
  FastPath failure → CapabilityLearned record soft-deleted immediately.
  Next run → fast-path query misses → LLM routing → UpsertAsync re-sediments on success → fast-path hits again.
  Closed loop: delete → LLM → re-sediment → re-hit. No more "infinite retry on bad capability".

V8 (cross-project template dedup, started 2026-07-14):
  Baseline: 223 helpers, 58 duplicates (post-V7), 4 dead code.
  Goal: reduce 58 duplicates via 6-cluster phased plan (P1 → P4).
  Rule: V8 only removes UNINTENTIONAL duplicates (no # OVERRIDDEN marker).
  End state: 42 duplicates (58 → 42, 27.6% reduction).

V9 (oneforma↔testing_coworker form consolidation, shipped 2026-08-10):
  17 IDENTICAL form helpers moved to shared_ui_helpers.py.tpl v9 section.
  17 DIFFERENT helpers marked # OVERRIDDEN(v9) in testing_coworker.
  _match_option_text closure dependency resolved (signature modified to
  accept _target_lower + _target_token as params).
  End state: 9 duplicates (42 → 9, 78.6% reduction from v8, 84.5% from v7).
  9 remaining duplicates are baseline tech debt for v10 (flow/ups form
  templates not yet consolidated).

Spec: .trae/specs/template-common-logic-extraction/spec.md (Reuse Rules v9 final)
Tracking: /helper-manifest page → V8 Cross-Project Template Dedup Roadmap panel.`;

/* ============================================================
 * V9 Shared-Layer Consolidation (oneforma ↔ testing_coworker)
 * ------------------------------------------------------------
 * Spec: .trae/specs/template-common-logic-extraction/spec.md
 *       section "Reuse Rules (v9 final)" + "v7→v8→v9 Progression"
 *
 * v9 (shipped 2026-08-10) consolidated the 31 form helpers
 * duplicated between oneforma/form_template.py.tpl and
 * testing_coworker/form_template.py.tpl into the shared layer.
 *
 * Result:
 *   - 17 IDENTICAL helpers moved to shared_ui_helpers.py.tpl v9 section
 *   - 17 DIFFERENT helpers marked # OVERRIDDEN(v9) in testing_coworker
 *   - Duplicate count: 42 → 9 (78.6% reduction)
 *   - 9 remaining are baseline tech debt for v10 (flow/ups form templates)
 *
 * This section teaches:
 *   - Before/after duplicate trajectory (v7 → v8 → v9)
 *   - 17 identical helpers moved (table)
 *   - 17 different helpers OVERRIDDEN (table)
 *   - 7 Reuse Rules (R1-R7, the v9 final contract)
 *   - Closure variable dependency pattern (_match_option_text case study)
 *   - Merge checklist for other developers' code (3 weeks stale, need to
 *     know what was done and why when merging back)
 * ========================================================== */

// v9 duplicate trajectory — before/after stats per phase
const V9_DUPLICATE_TRAJECTORY = [
  { key: 'v7',  phase: 'v7 Foundation',           date: '2026-07-21', before: '—',   after: '58', reduction: '—',    note: 'Modal/spinner/dropdown/upload extraction' },
  { key: 'v8',  phase: 'v8 Cross-Project Dedup',  date: '2026-08-08', before: '58',  after: '42',  reduction: '27.6%', note: 'P3-Cluster1/2/6 page/form/table helpers' },
  { key: 'v9',  phase: 'v9 Form Consolidation',   date: '2026-08-10', before: '42',  after: '9',   reduction: '78.6%', note: 'oneforma↔testing_coworker form helpers' },
  { key: 'v10', phase: 'v10 Future Work',          date: 'TBD',         before: '9',   after: '?',   reduction: 'TBD',   note: 'flow/ups form templates consolidation' },
];

// 17 IDENTICAL helpers moved to shared_ui_helpers.py.tpl v9 section (L3940+)
const V9_IDENTICAL_HELPERS_MOVED = [
  { key: '1',  helper: '_accept_select_in_modal_scope',  purpose: 'Accept select value within modal scope' },
  { key: '2',  helper: '_fill_date_field',                purpose: 'Fill date picker input with YYYY-MM-DD' },
  { key: '3',  helper: '_format_date_for_input',          purpose: 'Normalize various date formats to YYYY-MM-DD' },
  { key: '4',  helper: '_is_date_field_intent',           purpose: 'Detect if intent targets a date field' },
  { key: '5',  helper: '_is_date_picker_input',           purpose: 'Detect if element is a date picker input' },
  { key: '6',  helper: '_is_tinymce_el',                  purpose: 'Detect TinyMCE editor element' },
  { key: '7',  helper: '_locate_visible_modal_scope',    purpose: 'Locate visible modal container' },
  { key: '8',  helper: '_match_option_text',              purpose: 'Match dropdown option text (closure dep resolved — see case study)' },
  { key: '9',  helper: '_navigate_el_picker_to_date',    purpose: 'Navigate Element UI date picker to target month/year' },
  { key: '10', helper: '_normalize_placeholder_label',   purpose: 'Normalize placeholder label text' },
  { key: '11', helper: '_parse_month_token',              purpose: 'Parse month token from picker header' },
  { key: '12', helper: '_pick_nth_label',                purpose: 'Pick the Nth matching label (dedented from _resolve_input)' },
  { key: '13', helper: '_pin_form_to_modal_if_open',    purpose: 'Pin form scope to modal if a modal is open' },
  { key: '14', helper: '_read_el_picker_month_year',    purpose: 'Read Element UI picker month/year' },
  { key: '15', helper: '_select_value_matches',          purpose: 'Verify select value matches target' },
  { key: '16', helper: '_set_picker_input_native',       purpose: 'Set picker input value via native fill' },
  { key: '17', helper: '_wait_for_select_commit',        purpose: 'Wait for select value commit' },
];

// 17 DIFFERENT helpers marked # OVERRIDDEN(v9) in testing_coworker
// (kept local because they have real framework/behavioral/signature differences)
const V9_OVERRIDDEN_HELPERS = [
  { key: '1',  helper: '_fill_el_date_picker',                       reason: 'Framework diff',    detail: 'Element UI date picker navigation differs from Ant Design' },
  { key: '2',  helper: '_find_radio_option_in_container',           reason: 'Behavioral diff',   detail: 'testing_coworker radio container structure differs' },
  { key: '3',  helper: '_find_select_in_container',                  reason: 'Behavioral diff',   detail: 'select container layout differs' },
  { key: '4',  helper: '_locate_checkbox_by_field_and_option',       reason: 'Behavioral diff',   detail: 'checkbox field+option pairing differs' },
  { key: '5',  helper: '_locate_checkbox_by_field_label',            reason: 'Behavioral diff',   detail: 'checkbox field label resolution differs' },
  { key: '6',  helper: '_locate_choice_near_field_option',          reason: 'Behavioral diff',   detail: 'choice proximity logic differs' },
  { key: '7',  helper: '_locate_conditional_select_after_question',  reason: 'Behavioral diff',   detail: 'conditional select reveal pattern differs' },
  { key: '8',  helper: '_locate_date_input',                         reason: 'Framework diff',    detail: 'date input locator differs (Element UI vs Ant)' },
  { key: '9',  helper: '_locate_radio_by_field_and_option',          reason: 'Behavioral diff',   detail: 'radio field+option pairing differs' },
  { key: '10', helper: '_locate_select_by_instruction_block',        reason: 'Behavioral diff',   detail: 'select-by-instruction layout differs' },
  { key: '11', helper: '_locate_select_by_placeholder',              reason: 'Behavioral diff',   detail: 'select placeholder resolution differs' },
  { key: '12', helper: '_locate_topmost_modal_form',                reason: 'Framework diff',    detail: 'modal form topmost detection differs' },
  { key: '13', helper: '_locate_upload_input',                      reason: 'Framework diff',    detail: 'upload input locator differs' },
  { key: '14', helper: '_normalize_field_label',                     reason: 'Behavioral diff',   detail: 'field label normalization rules differ' },
  { key: '15', helper: '_read_ant_picker_month_year',               reason: 'Framework diff',    detail: 'Ant Design picker header reading (not Element UI)' },
  { key: '16', helper: '_read_select_display_text',                reason: 'Behavioral diff',   detail: 'select display text reading differs' },
  { key: '17', helper: '_try_reveal_conditional_select_row',        reason: 'Behavioral diff',   detail: 'conditional select row reveal pattern differs' },
];

// v9 final reuse rules — the contract enforced by Check 13 + Check 14
const V9_REUSE_RULES = [
  { key: 'R1', rule: 'Single Source of Truth',      detail: 'All shared helpers live in shared_ui_helpers.py.tpl. Fix a shared bug ONCE here — all projects inherit via prepend.' },
  { key: 'R2', rule: 'Mandatory Prepend',            detail: 'Every executor\'s _SAMPLE_CODE_TEMPLATE MUST start with _SHARED_HELPERS_CODE + "\\n" + ... Check 13 enforces.' },
  { key: 'R3', rule: 'OVERRIDDEN Marker',            detail: 'Project-local override MUST have # OVERRIDDEN[(scope)]: <rationale> within 5 lines above def. 5 valid reasons (see V8 card above).' },
  { key: 'R4', rule: 'HELPER_NAMES Whitelist',       detail: 'When moving a helper here, DELETE project-local def + ensure name is in project\'s HELPER_NAMES so ExecutorBase.build() includes it.' },
  { key: 'R5', rule: 'Closure Awareness',            detail: 'Nested helpers using closure vars must have signature modified to accept them as params (see _match_option_text case study below).' },
  { key: 'R6', rule: 'Ratchet Pattern',             detail: '9 baseline duplicates in manifest_baseline.json can only shrink. NEW duplicates fail Check 14.' },
  { key: 'R7', rule: 'Merge Verification',          detail: 'After merging other devs\' changes, run Check 13 + Check 14 (both must pass before commit).' },
];

// v9 closure variable case study — _match_option_text
const V9_CLOSURE_CASE_STUDY = `// BEFORE (oneforma/form_template.py.tpl, nested inside _select_option):
async def _select_option(locator, target):
    _target_lower = target.lower()
    _target_token = target.split()[0].lower()

    def _match_option_text(_text):                    # closure: uses _target_lower + _target_token
        if not _text or not _target_lower:
            return False
        _text_lower = str(_text).strip().lower()
        return (_target_lower in _text_lower) or (_target_token in _text_lower)

    # ... call sites use _match_option_text(_opt_text) ...

// AFTER (shared_ui_helpers.py.tpl v9 section, top-level):
def _match_option_text(_text, _target_lower="", _target_token=""):   # closure vars → params with defaults
    """Match dropdown option text against target (case-insensitive)."""
    if not _text or not _target_lower:
        return False
    _text_lower = str(_text).strip().lower()
    return (_target_lower in _text_lower) or (_target_token in _text_lower)

// Call sites updated to pass closure vars explicitly:
//   if _match_option_text(_opt_text, _target_lower, _target_token): ...`;

// v9 merge checklist — for the 3-weeks-stale merge scenario
const V9_MERGE_CHECKLIST = [
  { key: '1', step: 'Pull other devs\' changes to project templates',                                  who: 'You',     tool: 'git merge' },
  { key: '2', step: 'Run Check 13 (AST linter) — verifies shared helper prepend integrity',           who: 'Auto',    tool: 'python scripts/semantic_harness/_99_audit/_run_check13_quick.py' },
  { key: '3', step: 'Run Check 14 (duplicate ratchet) — verifies no new duplicates introduced',       who: 'Auto',    tool: 'python scripts/semantic_harness/_99_audit/_run_check14_quick.py' },
  { key: '4', step: 'If Check 14 reports NEW_DUPLICATE: delete the project-local def, use shared',     who: 'You',     tool: 'manual edit' },
  { key: '5', step: 'If they ADDED a helper that duplicates an existing shared one, dedup it',        who: 'You',     tool: 'manual edit' },
  { key: '6', step: 'If they MODIFIED a shared helper here, run regression tests',                    who: 'You',     tool: 'python -m pytest tests/adhoc/test_p_fix_shared_helpers_all_projects.py' },
  { key: '7', step: 'If they DELETED a shared helper, Check 13 catches undefined references',         who: 'Auto',    tool: 'Check 13 UNDEFINED_REFERENCE' },
  { key: '8', step: 'Commit only after both checks pass (0 errors, 0 new duplicates)',                who: 'You',     tool: 'git commit' },
];

// ─── P-Fix-SelectMenuItemRoute (2026-08-11): Action Routing Logic ──────
// v9 post-shipping fix — documents the routing logic change for select+menu_item.
// Added 2026-08-11 after the "Select 'Testing Coworker' in project navigator" bug.
// This is not a new helper extraction; it's a routing-layer fix that affects
// how the shared layer is consumed by form_executor vs page_executor.

// V9_ROUTING_BUG_SUMMARY — the bug that motivated this fix
const V9_ROUTING_BUG_SUMMARY = `// Bug (runGuid=851c90cb Step 1):
//   Step: "Select 'Testing Coworker' in project navigator"
//   LLM standardize output: action=select, target_type=menu_item, context=menu
//
// Routing layer (nl_tools_registry.py L993):
//   OLD: _is_form_action = (
//          (action == "select" and target_type in
//             ("dropdown", "menu_item", "listbox", "combobox", "")) or ...
//        )
//   → select+menu_item classified as form_action → routed to form_executor
//   → form_executor._locate_select(label="project navigator") looks for
//     <select>/dropdown element matching the label → not found → step failed
//   → downstream cascade: session cleaned → "Session does not exist" on later cases
//
// NEW: _is_form_action = (
//        (action == "select" and target_type in
//           ("dropdown", "listbox", "combobox", "")) or ...
//      )
//   → select+menu_item classified as page_action → routed to page_executor
//   → page_executor._navigate_menu("Testing Coworker") → menu navigation success`;

// V9_ROUTING_RULES — the action+target_type routing matrix (post-fix)
const V9_ROUTING_RULES = [
  { key: '1',  combo: 'select + dropdown',   routes: 'form_executor',  status: 'OK',        note: 'Form dropdown control' },
  { key: '2',  combo: 'select + listbox',     routes: 'form_executor',  status: 'OK',        note: 'Form listbox control' },
  { key: '3',  combo: 'select + combobox',   routes: 'form_executor',  status: 'OK',        note: 'Form combobox control' },
  { key: '4',  combo: 'select + ""',          routes: 'form_executor',  status: 'OK',        note: 'Legacy fallback (empty type)' },
  { key: '5',  combo: 'select + menu_item',   routes: 'page_executor',  status: 'FIXED',     note: 'Menu navigation via _navigate_menu (was bug, fixed 2026-08-11)' },
  { key: '6',  combo: 'select + text',       routes: 'page_executor',  status: 'OK',        note: 'Page text selection' },
  { key: '7',  combo: 'select + row',         routes: 'page_executor',  status: 'OK',        note: 'Table row selection' },
  { key: '8',  combo: 'select + radio',      routes: 'page_executor',  status: 'RISK',      note: 'Prompt forces context=form so LLM should not route here. If misclassified, page_executor has no radio handler' },
  { key: '9',  combo: 'select + checkbox',   routes: 'page_executor',  status: 'RISK',      note: 'Same as radio — prompt forces context=form' },
  { key: '10', combo: 'select + switch',    routes: 'page_executor',  status: 'RISK',      note: 'Same as radio — prompt forces context=form' },
  { key: '11', combo: 'click + menu_item',   routes: 'page_executor',  status: 'OK',        note: 'Menu click (unchanged, always page-level)' },
  { key: '12', combo: 'click + button',      routes: 'page_executor',  status: 'OK',        note: 'Page button click (menu_item/tab/text/link/button are all in _page_level_types)' },
];

// V9_ACTION_BLOCKS_OVERLAP — which actions exist in BOTH form and page executors
const V9_ACTION_BLOCKS_OVERLAP = [
  { key: 'oneforma',        formActions: 'clear, click, fill, keyboard, select, submit, toggle, upload, verify',                        pageActions: 'click, click:*, fill, keyboard, navigate, verify, wait',                              overlap: 'click, fill, keyboard, verify' },
  { key: 'flow',            formActions: 'clear, click, fill, keyboard, select, select:dropdown, submit, toggle, upload, verify',        pageActions: 'click, click:*, fill, keyboard, navigate, select_date, verify, wait',                 overlap: 'click, fill, keyboard, verify' },
  { key: 'ups',             formActions: 'clear, click, fill, keyboard, select, submit, toggle, upload, verify',                        pageActions: 'click, click:*, fill, keyboard, navigate, verify, wait',                              overlap: 'click, fill, keyboard, verify' },
  { key: 'testing_coworker', formActions: 'clear, click, fill, keyboard, select, submit, toggle, upload, verify',                       pageActions: 'clear, click, click:*, fill, hover, keyboard, navigate, select, verify, wait',         overlap: 'clear, click, fill, keyboard, select, verify' },
];

// V9_THREE_FIXES — the 3 fixes applied for P-Fix-SelectMenuItemRoute
const V9_THREE_FIXES = [
  { key: '1', file: 'nl_tools_registry.py',                                    lines: 'L992-1041',   change: 'Removed menu_item from select condition in _is_form_action',  why: 'select+menu_item should route to page_executor (menu navigation), not form_executor (dropdown control)' },
  { key: '2', file: 'testing_coworker/templates/page_template.py.tpl',         lines: 'L2574-2614', change: 'Added menu_item branch to select action (calls _navigate_menu)', why: 'After routing fix, page_executor must handle select+menu_item — otherwise falls through to "Unsupported target type"' },
  { key: '3', file: 'testing_coworker/page_executor.py',                       lines: 'L72-110',    change: 'Split _PAGE_ACTION_WAIT into wait+select+hover (3 independent ACTION_BLOCKs)', why: 'select must be in ACTION_BLOCKS or build() raises KeyError. Side benefit: smaller wait scripts' },
];

// V9_HARNESS_NA_NOTE — why pure-harness cases don't trigger this bug
const V9_HARNESS_NA_NOTE = `// Why pure-harness cases don't trigger this bug:
//
// case_generator_v2.py L322-339 generates menu navigation as:
//   "Click header menu 'X'"
//   "Hover 'Parent' header menu then click 'Child'"
//   "Navigate to {page_name} page"
//
// scenario_templates.py L72-90 templates:
//   "Click 'X' button"
//   "Select 'value' from the 'label' dropdown"   ← dropdown, not menu_item
//   "Navigate to X page"
//
// The bug ONLY triggers when:
//   - Hand-written cases use "Select 'X' in project navigator" phrasing, OR
//   - Recording generates "Select 'X' in <Y-region>" text, OR
//   - LLM standardize chooses action=select instead of action=navigate
//     for menu navigation text (which it does naturally for "Select" verbs)
//
// standardize_ambiguity_linter.py L71-108 has regex patterns for
// "Select 'X' in Y" and recommends rewrite to "Click 'X' menu item"
// or "Select 'X' from 'Y' dropdown" — but the linter runs at audit time,
// not at runtime, so it cannot prevent the bug at execution time.`;


// ─── Harness vs Execution Asymmetry data ─────────────────────────────
const HARNESS_VS_EXECUTION_DIMENSIONS = [
  { key: '1', dimension: 'Step visibility / 步骤可见性', harness: 'ALL steps visible at once / 全步骤同时可见', execution: 'Only current + past steps / 仅当前 + 已执行步骤' },
  { key: '2', dimension: 'Cross-step analysis / 跨步骤分析', harness: 'Can check step N references step M / 可校验步骤 N 引用步骤 M', execution: 'Cannot — future steps unknown / 不可能 — 未来步骤未知' },
  { key: '3', dimension: 'Helper registration / Helper 注册', harness: 'Can verify ALL helpers are registered / 可校验全部 helper 已注册', execution: 'Discovers missing helper at runtime → NameError / 运行时才发现 → NameError' },
  { key: '4', dimension: 'Label consistency / 标签一致性', harness: 'Can cross-check labels against DNA registry / 可与 DNA 注册表交叉校验', execution: 'Discovers mismatch per-step → "Button not found" / 逐步发现 → "Button not found"' },
  { key: '5', dimension: 'Form reachability / 表单可达性', harness: 'Can verify fill is preceded by form-open / 可校验 fill 之前有 form-open', execution: 'Discovers FORM_NOT_OPEN at fill time / 在 fill 时才报 FORM_NOT_OPEN' },
  { key: '6', dimension: 'Cost of failure / 失败成本', harness: 'Cheap (re-generate, no browser) / 便宜 (重新生成，无浏览器)', execution: 'Expensive (browser session, login, partial state) / 昂贵 (浏览器会话、登录、部分状态)' },
];

const FAILURE_PATTERN_CATEGORIES = [
  { key: 'A', category: 'A. Helper Registration Gap / Helper 注册缺口', pattern: 'Template references helper but bundle doesn\'t include it / 模板引用 helper 但 bundle 未包含', feasibility: 'Trivial — AST scan + diff / 轻易 — AST 扫描 + diff', staticCheckable: true },
  { key: 'B', category: 'B. Label/DNA Drift / 标签/DNA 漂移', pattern: 'IntentHint label doesn\'t match DNA registry / IntentHint 标签与 DNA 注册表不符', feasibility: 'Easy — cross-check YAML / 容易 — 交叉校验 YAML', staticCheckable: true },
  { key: 'C', category: 'C. Cross-Step Reachability / 跨步骤可达性', pattern: 'Fill step without prior form-open click / fill 步骤缺少前置 form-open 点击', feasibility: 'Medium — dependency graph / 中等 — 依赖图', staticCheckable: true },
  { key: 'D', category: 'D. Field Serialization Gap / 字段序列化缺口', pattern: 'POCO has field but serializer skips it / POCO 有字段但序列化器跳过', feasibility: 'Easy — schema diff / 容易 — schema diff', staticCheckable: true },
  { key: 'E', category: 'E. Strict-Mode False Positive / Strict-Mode 误报', pattern: 'STRICT mode upgrades valid AJAX behavior to fail / STRICT 把合法 AJAX 行为升级为失败', feasibility: 'Hard — runtime DOM delta / 困难 — 运行时 DOM delta', staticCheckable: false },
  { key: 'F', category: 'F. Toast/Modal Timing / Toast/Modal 时序', pattern: 'Toast auto-dismisses before verify checks / verify 检查前 Toast 自动消失', feasibility: 'Hard — runtime timing / 困难 — 运行时时序', staticCheckable: false },
];

// ─── AI Tool Debugging & Fix Logic data ──────────────────────────────
const FIX_CARDS_BY_CATEGORY = [
  {
    key: 'infra',
    title: 'Infrastructure / 基础设施',
    range: 'L1-L2',
    icon: '🔧',
    color: '#08979c',
    bg: '#e6fffb',
    cards: [
      { id: 'L1', problem: 'P-Fix-FingerprintDrift — Helper injection failed (NameError)', rootCause: 'template fingerprints mismatched', fix: 'regenerate fingerprints', prevention: 'Check A' },
      { id: 'L2', problem: 'template_fingerprints mismatch', rootCause: 'data contract drift', fix: 'regen fingerprints', prevention: 'Check A' },
      { id: 'L2.5', problem: 'IntentHint "project": "" empty string', rootCause: 'backflow not triggered', fix: 'condition 改为 if _project and not', prevention: 'Check D' },
    ],
  },
  {
    key: 'nav',
    title: 'Navigation / 导航',
    range: 'L3-L4',
    icon: '🧭',
    color: '#1890ff',
    bg: '#e6f7ff',
    cards: [
      { id: 'L3', problem: 'NavMenu URL fallback false positive', rootCause: 'SPA bounce-back undetected', fix: '1.5s 二次验证 (re-verify after 1.5s)', prevention: 'Check C' },
      { id: 'L4', problem: 'SPA project context not set', rootCause: 'localStorage.selectedProject not validated', fix: 'project_selector DNA 验证', prevention: 'Check B' },
    ],
  },
  {
    key: 'state',
    title: 'State Machine / 状态机',
    range: 'L5-L6',
    icon: '🎚️',
    color: '#722ed1',
    bg: '#f9f0ff',
    cards: [
      { id: 'L5', problem: 'RunStatus=3 RunResult=2 but EndRunTime=NULL', rootCause: 'save order', fix: 'sync EndRunTime', prevention: 'Check D' },
      { id: 'L6', problem: 'FailureCategory=NONE', rootCause: 'no NAVIGATION category', fix: 'add enum + classifier', prevention: 'Check D' },
    ],
  },
  {
    key: 'form',
    title: 'Form / 表单',
    range: 'L7, L9, L10, L11',
    icon: '📝',
    color: '#fa8c16',
    bg: '#fff7e6',
    cards: [
      { id: 'L7', problem: 'form fill doesn\'t use recorded_locator', rootCause: 'label-only location', fix: 'prioritize recorded_locator', prevention: 'Check D' },
      { id: 'L9', problem: '_locate_input label matching fails', rootCause: 'no DOM probe fallback', fix: 'multi-strategy DOM probe', prevention: 'Check A' },
      { id: 'L10', problem: 'triple-quoted constants not externalized', rootCause: 'flat extraction skips multi-line', fix: 'extend _EXTERNALIZE_CONSTANTS', prevention: 'Check A' },
      { id: 'L11', problem: 'FORM_NOT_OPEN', rootCause: 'no form-open click before fill', fix: '_try_auto_open_form', prevention: 'Check C' },
    ],
  },
  {
    key: 'verify',
    title: 'Verify / 校验',
    range: 'P1-P12, P15-P16, P18-P19',
    icon: '✅',
    color: '#52c41a',
    bg: '#f6ffed',
    cards: [
      { id: 'P1', problem: 'verify boolean expected "True" → "Text not found: True"', rootCause: 'assert_type not inferred', fix: 'infer assert_type + visible branch', prevention: 'Check D' },
      { id: 'P5', problem: 'assertion.type missing defaults to "text"', rootCause: 'no inference logic', fix: 'infer from operator/target_type', prevention: 'Check D' },
      { id: 'P6', problem: 'empty toast label', rootCause: 'label empty', fix: 'CSS selector fallback', prevention: 'Check D' },
      { id: 'P7', problem: '_scope_ctx undefined in visible branch', rootCause: 'variable not defined', fix: 'define _scope_ctx', prevention: 'Check A' },
      { id: 'P8-P10', problem: 'table operator inference', rootCause: 'operator type ambiguous', fix: 'direct assertion_type from operator/target_type', prevention: 'Check D' },
      { id: 'P11-P12,P20-P21,P24-D', problem: 'toast soft-pass logic', rootCause: 'over-strict pass conditions', fix: 'broad soft-pass conditions', prevention: 'Check C' },
      { id: 'P15', problem: 'verify project passthrough', rootCause: 'project field dropped', fix: 'preserve project field', prevention: 'Check D' },
      { id: 'P16', problem: 'project URL fallback', rootCause: 'project not in intent', fix: 'detect from browser URL', prevention: 'Check D' },
      { id: 'P18-P19', problem: 'table cell/row mismatch', rootCause: 'header/row counting off', fix: 'skip empty headers, skip measure rows', prevention: 'Check C' },
    ],
  },
  {
    key: 'strict',
    title: 'Strict Mode / 严格模式',
    range: 'L8, L14-C',
    icon: '🚦',
    color: '#cf1322',
    bg: '#fff1f0',
    cards: [
      { id: 'L8', problem: 'SUBMIT_NO_FEEDBACK escalated to fail', rootCause: 'strict-mode over-escalation', fix: 'dom_delta>0 exemption', prevention: 'Check E (label whitelist)' },
      { id: 'L14-C', problem: 'NO_REFRESH escalated on Search/Filter', rootCause: 'exempt labels missing', fix: 'expand exempt labels', prevention: 'Check E' },
    ],
  },
  {
    key: 'toast',
    title: 'Toast/Modal',
    range: 'P11, P20-P21, P24-D',
    icon: '💬',
    color: '#eb2f96',
    bg: '#fff0f6',
    cards: [
      { id: 'P11', problem: 'toast auto-dismisses', rootCause: 'timing race', fix: 'soft-pass when modal closed + no error', prevention: 'Check F' },
      { id: 'P20', problem: 'modal/error selectors too broad', rootCause: 'permanent element matched', fix: 'remove permanent element selectors', prevention: 'Check F' },
      { id: 'P21', problem: 'toast disappears between check and final', rootCause: 're-check missing', fix: 'recheck modal/error', prevention: 'Check F' },
      { id: 'P24-D', problem: 'relaxed modal condition', rootCause: 'over-strict modal check', fix: 'soft-pass when no error', prevention: 'Check F' },
    ],
  },
];

// ─── Tab 14: Scenario Template Library — Data ─────────────────────────

// 4 template categories
const TEMPLATE_CATEGORIES = [
  { key: '1', type: 'Page-level', typeCn: '页面级', count: 22, desc: 'End-to-end business flows (CRUD, search, sort, navigate)', descCn: '端到端业务流程（增删改查、搜索、排序、导航）', color: 'blue' },
  { key: '2', type: 'Cross-object', typeCn: '跨实体', count: 3, desc: 'Parent-child entity flows (cascade delete, cross-nav)', descCn: '父子实体流程（级联删除、跨实体导航）', color: 'purple' },
  { key: '3', type: 'Phase S Variants', typeCn: '边界变体', count: 4, desc: 'Boundary / duplicate / cancel / no-result variants', descCn: '边界值 / 重复 / 取消 / 无结果变体', color: 'orange' },
  { key: '4', type: 'Element-level', typeCn: '元素级', count: 3, desc: 'Single-element verify (required field, sort, cell content)', descCn: '单元素验证（必填字段、排序、单元格内容）', color: 'green' },
];

// Key templates (top 10 by importance)
const KEY_TEMPLATES = [
  { key: 'P1',  name: 'Create Entity',           nameCn: '创建实体',       minSteps: 7, coreAction: 'Add → Fill → Save → Verify row',           applicability: 5 },
  { key: 'P2',  name: 'Update Entity',           nameCn: '更新实体',       minSteps: 6, coreAction: 'Edit → Modify → Save → Verify',             applicability: 5 },
  { key: 'P3',  name: 'Delete Entity',            nameCn: '删除实体',       minSteps: 5, coreAction: 'Delete → Confirm → Verify gone',            applicability: 5 },
  { key: 'P4',  name: 'Search / Filter',          nameCn: '搜索 / 过滤',    minSteps: 5, coreAction: 'Fill search → Verify filtered → Clear',    applicability: 5 },
  { key: 'P5',  name: 'Modal Operation',          nameCn: '模态框操作',     minSteps: 6, coreAction: 'Open modal → Fill → Save → Verify closed',  applicability: 4 },
  { key: 'P7',  name: 'Multi-step Form',           nameCn: '多步表单',       minSteps: 8, coreAction: 'Fill S1 → Next → Fill S2 → Submit',         applicability: 3 },
  { key: 'P15', name: 'Progressive Validation',   nameCn: '渐进式验证',     minSteps: 6, coreAction: 'Trigger error → Verify → Fill correct',     applicability: 5 },
  { key: 'P17', name: 'Bidirectional Sort',        nameCn: '双向排序',       minSteps: 6, coreAction: 'Sort asc → Verify → Sort desc → Verify',   applicability: 5 },
  { key: 'P23', name: 'Confirmation Both Paths',  nameCn: '确认双路径',     minSteps: 8, coreAction: 'Delete → Cancel → Re-delete → Confirm',    applicability: 4 },
  { key: 'P50', name: 'Cross-Object Create',      nameCn: '跨实体创建',     minSteps: 7, coreAction: 'Create parent → Create child → Verify link', applicability: 2 },
];

// v7 Action Handler architecture stats
const ACTION_HANDLER_STATS = [
  { key: '1', metric: 'Centralized Handlers',  value: '15',    desc: 'navigate, fill_field, verify_result, open_form, submit_form, close_form, select_row, search_filter, delete_entity, sort_column, switch_tab, upload_file + 3 helpers' },
  { key: '2', metric: 'Templates Migrated',    value: '32/32', desc: 'ALL 32 scenario templates now use centralized helpers (P4→P6 complete)' },
  { key: '3', metric: 'Local Helpers Replaced', value: '55',   desc: '_navigate_action (29) + _find_add_button (5) + _find_submit_button (10) + _find_edit/delete/cancel (5) + _find_add_button_source (8)' },
  { key: '4', metric: 'Project Override Support', value: 'Yes', desc: 'BaseLoginStrategy pattern: registry returns default unless project-specific override registered' },
  { key: '5', metric: 'Unit Tests',             value: '120+',  desc: 'test_action_handlers.py: pure-function tests for every handler' },
  { key: '6', metric: 'Regression Tests',       value: '469',   desc: 'All passing after P6 migration (2 pre-existing P3 row-select failures)' },
];

// Cross-project applicability data
const APPLICABILITY_DATA = [
  { key: '1', project: 'Testing Coworker',  projectType: 'Admin + CRUD',  templatesMatched: '28/32',  matchRate: '87.5%', note: 'Self-testing dogfood project; 32 pages probed, 420+ boundary cases' },
  { key: '2', project: 'OneForma',          projectType: 'Admin + CRUD',  templatesMatched: '25/32',  matchRate: '78.1%', note: '17 pages, 4 executors wired; ElementUI framework' },
  { key: '3', project: 'Flow / UPS',        projectType: 'Admin + CRUD',  templatesMatched: '24/32',  matchRate: '75.0%', note: 'Similar UI patterns; shared_ui_helpers.py.tpl v9 consolidated' },
  { key: '4', project: 'Intune',            projectType: 'Admin Portal',  templatesMatched: '20/32',  matchRate: '62.5%', note: 'Fluent UI (.ms-Dialog vs .ant-modal); framework diff requires overrides' },
  { key: '5', project: 'Centrifuge Pricing', projectType: 'Admin + Table', templatesMatched: '22/32',  matchRate: '68.8%', note: 'Radix UI pushState; table-heavy pages dominate' },
];

// Applicability boundaries (critical assessment)
const APPLICABILITY_BOUNDARIES = [
  { key: '1', boundary: 'Non-standard UI framework',  boundaryCn: '非标准 UI 框架',      impact: 'Partial',  detail: 'Fluent UI / Radix UI / custom CSS → _derive_intent_hint needs standard selector patterns; action handler registry supports project overrides' },
  { key: '2', boundary: 'Canvas / WebGL only',        boundaryCn: '纯 Canvas / WebGL',    impact: 'None',     detail: 'Templates depend on DOM elements; Canvas apps need completely different testing approach' },
  { key: '3', boundary: 'Non-CRUD application',       boundaryCn: '非 CRUD 应用',         impact: 'Partial',  detail: 'Video/streaming platforms: only P8 (navigate), P11 (tab), P22 (refresh) apply; P1-P3 produce 0 cases (self-skip)' },
  { key: '4', boundary: 'Pure display website',       boundaryCn: '纯展示网站',           impact: 'Minimal',  detail: 'P8 (navigate) + P22 (refresh) only; no forms/tables → most templates self-skip correctly' },
  { key: '5', boundary: 'Mobile native / H5',         boundaryCn: '移动端原生 / H5',      impact: 'Needs adaptation', detail: 'Touch gestures differ from click; selector strategies differ; requires project-specific override registration' },
];

// ─── Tab 15: New Project Onboarding Checklist — Data ─────────────────

// Section 1: two-layer isolation model — resources that MUST resolve in project scope
const ISOLATION_SCOPED_RESOURCES = [
  {
    key: 'res-1',
    icon: UserOutlined,
    resource: 'AccountId',
    why: 'The AgentAccount driving MCP execution must belong to this project — a leaked account silently runs cases under another project\'s tenant.',
    verify: 'SQL: SELECT ProjectId FROM AgentAccount WHERE AccountId = <agent-account> — must return YOUR project.',
  },
  {
    key: 'res-2',
    icon: GlobalOutlined,
    resource: 'EnvironmentId',
    why: 'Every environment belongs exclusively to one project. RunHistory rows carrying a foreign EnvironmentId execute against the wrong data.',
    verify: 'SQL: SELECT EnvironmentId FROM TestCaseRunHistoryEntity WHERE ProjectId = <your-project> — every row must return an EnvironmentId owned by this project.',
  },
  {
    key: 'res-3',
    icon: DatabaseOutlined,
    resource: 'DNA Registry',
    why: 'Element DNA (locators, labels, fingerprints) is project-scoped. A cross-project DNA hit binds generated cases to foreign elements.',
    verify: 'DNA registry entries for your pages carry your ProjectId — no DNA key resolves in two projects.',
  },
  {
    key: 'res-4',
    icon: SyncOutlined,
    resource: 'Re-probe Queue',
    why: 'Re-probe requests must be queued per project — otherwise one project\'s re-probe rewrites another project\'s element registry.',
    verify: 'Filter the re-probe queue by ProjectId — only your project\'s pages appear; no foreign page is queued.',
  },
  {
    key: 'res-5',
    icon: TagOutlined,
    resource: 'intent_hint.project',
    why: 'Generated intent_hints must carry the project field end-to-end. An empty or foreign project field makes verify steps fall back to URL guessing.',
    verify: 'Inspect generated case JSON: intent_hint.project == your project on every step (never "" or null).',
  },
];

// Section 1: isolation verification operations — run ALL before first execution
const ISOLATION_VERIFY_OPS = [
  {
    key: 'verify-op-1',
    op: 'SELECT EnvironmentId FROM TestCaseRunHistoryEntity WHERE ProjectId = <your-project>',
    expect: 'Every returned EnvironmentId belongs to the project\'s own Environment (DealForce lesson: rows were bound to Testing Coworker Local Dev).',
  },
  {
    key: 'verify-op-2',
    op: 'SELECT ProjectId FROM AgentAccount WHERE AccountId = <agent-account>',
    expect: 'Returns exactly your ProjectId — the agent account is owned by the project.',
  },
  {
    key: 'verify-op-3',
    op: 'Check DNA registry keys for your pages',
    expect: 'All DNA entries carry your ProjectId; no key is shared across projects.',
  },
  {
    key: 'verify-op-4',
    op: 'Filter the re-probe queue by ProjectId',
    expect: 'Only your project\'s pages are queued for re-probe.',
  },
  {
    key: 'verify-op-5',
    op: 'Inspect intent_hint.project on generated cases',
    expect: 'Every step carries your project id — no empty string, no foreign project.',
  },
];

// Section 2: four lessons not consolidated — each row = one cross-project bug family
const FOUR_LESSONS_DATA = [
  {
    key: 'lesson-1',
    lesson: 'Project isolation is not automatic',
    firstSeen: 'AccountId leak (fixed in an earlier project)',
    recurredIn: 'DealForce — EnvironmentId leak (RunHistory bound to Testing Coworker Local Dev)',
    symptom: 'Cases execute under a foreign account / environment; RunHistory rows carry another project\'s EnvironmentId.',
    rootCause: 'Cross-project resources resolved via global lookup instead of ProjectId scoping — isolation was assumed, never validated.',
    prevention: 'All 5 scoped resources (AccountId / EnvironmentId / DNA registry / re-probe queue / intent_hint.project) MUST resolve through ProjectId.',
    verify: 'Query RunHistory EnvironmentId — every row belongs to the project\'s own Environment.',
  },
  {
    key: 'lesson-2',
    lesson: 'Sidebar global elements drown page test points',
    firstSeen: 'DealForce',
    recurredIn: 'Any project with a persistent global sidebar / left nav',
    symptom: '59% of test points killed by the non-ASCII label filter; pages end with 0 points and 0 cases.',
    rootCause: 'The 16–18 emoji sidebar buttons were copied into every page\'s probe inventory; the label filter then killed the whole page.',
    prevention: 'Scope element capture to the page content container — exclude persistent global regions before counting test points.',
    verify: 'test_points.json per-page count > 0 for every page; each page keeps ≥ 1 generated case.',
  },
  {
    key: 'lesson-3',
    lesson: 'Single-page form vs List+Create need different opener strategies',
    firstSeen: 'DealForce — single-page form pages',
    recurredIn: 'Any project mixing List+Create and single-page form layouts',
    symptom: 'Cases click "Create" on a single-page form → submit an empty form → fail.',
    rootCause: 'Opener strategy assumed a List+Create layout (click "Add" opens the form); a single-page form has no list container, so the opener click submits instead.',
    prevention: 'Detect the form layout first: List+Create keeps the "Add" opener; single-page form cases must start with a field fill.',
    verify: 'Generated case steps for form pages start with a field fill, not an opener click.',
  },
  {
    key: 'lesson-4',
    lesson: 'Label cleanup must be symmetric',
    firstSeen: 'DealForce — multi-line sidebar labels (e.g. "📊\\nIntelligence Hub")',
    recurredIn: 'Any project with multi-line / newline-containing labels',
    symptom: 'Legitimate link cases killed by the executability gate — the label exists in the index but the executability check cannot find it.',
    rootCause: 'case_generator_v2 cleaned newlines out of labels, but the element_case_builder label index kept raw multi-line labels — two normalizations diverged.',
    prevention: 'Label normalization must be ONE shared utility used by both the generator and the label index — cleanup applied symmetrically.',
    verify: 'case_generator_v2 and element_case_builder use the same label normalization; no label in the index still contains "\\n".',
  },
];

// Section 3: 7-stage onboarding checklist — every item is a gate with a concrete verify op
const CHECKLIST_STAGES_DATA = [
  {
    key: 'stage-1',
    title: 'Config',
    icon: ControlOutlined,
    color: '#1890ff',
    items: [
      { key: 'cfg-1', text: 'Project config.yaml exists', verify: 'File present in the project config root; project id, URL and login strategy all filled.' },
      { key: 'cfg-2', text: 'Scan profile loaded', verify: 'Pipeline startup log prints the scan profile name matching this project.' },
      { key: 'cfg-3', text: 'Ontology paths configured', verify: 'config.yaml ontology paths point to existing directories — no missing-path warnings in the log.' },
    ],
  },
  {
    key: 'stage-2',
    title: 'Probe',
    icon: ScanOutlined,
    color: '#13c2c2',
    items: [
      { key: 'prb-1', text: 'nav_menu_inventory.json has all pages', verify: 'Page count in nav_menu_inventory.json equals the pages you can actually reach in the UI.' },
      { key: 'prb-2', text: 'route_to_menu.json complete', verify: 'Every route maps to a real menu entry — no route falls back to a generic "header menu" match.' },
      { key: 'prb-3', text: 'test_points.json per-page > 0', verify: 'No page has an empty test-point list (sidebar flood kills pages — see Lesson 2).' },
      { key: 'prb-4', text: 'element_registry.json has create buttons + form fields', verify: 'Registry contains the create button and the real form fields for every CRUD page.' },
    ],
  },
  {
    key: 'stage-3',
    title: 'Isolation Validation',
    icon: SafetyOutlined,
    color: '#52c41a',
    items: [
      { key: 'iso-c-1', text: 'AgentAccount belongs to the project environment', verify: 'SQL: SELECT ProjectId FROM AgentAccount WHERE AccountId = <agent-account> returns your project.' },
      { key: 'iso-c-2', text: 'EnvironmentId scoped to the project', verify: 'SQL: SELECT EnvironmentId FROM TestCaseRunHistoryEntity WHERE ProjectId = <your-project> — all rows return the project\'s own environment.' },
      { key: 'iso-c-3', text: 'DNA registry project-scoped', verify: 'DNA entries for your pages carry your ProjectId; no cross-project DNA key.' },
    ],
  },
  {
    key: 'stage-4',
    title: 'Case Generation',
    icon: ThunderboltOutlined,
    color: '#722ed1',
    items: [
      { key: 'gen-1', text: 'No ghost "Add" button', verify: 'Every P1 case\'s Add button is runtime-visible (runtime census confirmed), not static-only.' },
      { key: 'gen-2', text: 'P17 only with sort evidence', verify: 'P17 (bidirectional sort) cases only exist on tables with a detected sortable column.' },
      { key: 'gen-3', text: 'Form field cases match the real form', verify: 'Fill steps reference fields that exist in element_registry.json for that page; form pages start with field fill (Lesson 3).' },
    ],
  },
  {
    key: 'stage-5',
    title: 'Precheck',
    icon: CarryOutOutlined,
    color: '#fa8c16',
    items: [
      { key: 'pre-1', text: 'SSO session valid', verify: 'Precheck validates the SSO session before import — re-login if the session has expired.' },
      { key: 'pre-2', text: 'No auth_redirect_to_login skips', verify: 'Console / run log shows zero skips with reason auth_redirect_to_login.' },
    ],
  },
  {
    key: 'stage-6',
    title: 'Import & Execute',
    icon: PlayCircleOutlined,
    color: '#eb2f96',
    items: [
      { key: 'exe-1', text: 'RunHistory EnvironmentId correct', verify: 'After the first run: SELECT EnvironmentId FROM TestCaseRunHistoryEntity WHERE ProjectId = <your-project> — rows carry YOUR environment (Lesson 1).' },
      { key: 'exe-2', text: 'Suite page shows stats', verify: 'The suite page in the web UI renders pass / fail / skip statistics for the imported suite.' },
      // P-Fix batch 2026-09-11: persisted hints do NOT auto-refresh on standardizer upgrades
      { key: 'exe-3', text: 'Persisted hints refreshed after standardizer upgrades', verify: 'After any batch_standardizer guard change, run scripts/ops/hint_refresh_sweep.py --project <p>: stale detection (BaseModifyTime vs IntentHintObtainedAt) only fires when a CASE was edited — it never fires when the STANDARDIZER code changed. Report gate: generic_menu_labels_before > 0 must drop to generic_menu_labels_left = 0.' },
    ],
  },
  {
    key: 'stage-7',
    title: 'Observability',
    icon: FundViewOutlined,
    color: '#f5222d',
    items: [
      { key: 'obs-1', text: 'Console stages show counts even when skipped', verify: 'Every pipeline stage prints an item count — a skipped stage prints 0, never silence.' },
      // P-Monitor-StageMapVisibility gates (2026-09-02, DealForce run9 lessons)
      { key: 'obs-2', text: 'Stage Map shows the latest FULL run (RunType gate)', verify: 'After a full pipeline run, the Harness Console Stage Map run timestamp matches that run. Case-level runs (case-*/suite-*/batch-* modes) must NEVER replace it — SQL: latest shadowing rows carry RunType=case.' },
      { key: 'obs-3', text: 'DB migrations applied after deploy', verify: 'Debug builds SKIP EF auto-migrate — after deploying any EF migration, run: SELECT TOP 1 MigrationId FROM __EFMigrationsHistory and confirm it matches the newest migration file in YiSha.Data.EF/Migrations.' },
      { key: 'obs-4', text: 'Running services use the latest build', verify: 'Compare each dotnet process start time with the dll LastWriteTime in bin/Debug — if the process predates the build, restart it (a restarted process still serving old code was the DealForce 15:11 NULL-RunType root cause).' },
      { key: 'obs-5', text: 'Case-funnel drop reasons reviewed', verify: 'pipeline_run_report.txt IMPACT section: every drop reason (whole_case_validation_failed / dry_run_failed / precheck drops like unsupported drag action) is reviewed — an unexplained drop is a generation bug, not noise.' },
    ],
  },
];

// Section 4: common pitfalls quick reference — one line each
const PITFALLS_DATA = [
  { key: 'pf-1', pitfall: 'Account leak', symptom: 'Agent executes cases under another project\'s account.', rootCause: 'AgentAccount resolved globally, not scoped by ProjectId.', prevention: 'Resolve AccountId through ProjectId; SQL-verify before the first run.' },
  { key: 'pf-2', pitfall: 'Environment leak', symptom: 'RunHistory rows carry a foreign EnvironmentId.', rootCause: 'EnvironmentId fell back to the first environment in the table.', prevention: 'Always resolve EnvironmentId from the project\'s own environment list; SQL-check after first import.' },
  { key: 'pf-3', pitfall: '"header menu" label misroute', symptom: 'Cases click a "header menu" entry that does not exist.', rootCause: 'Nav intent matched a generic header label instead of the menu inventory.', prevention: 'Complete route_to_menu.json first; menu resolution prefers nav_menu_inventory entries.' },
  { key: 'pf-4', pitfall: 'Ghost "Add" button', symptom: 'Cases click an Add button that is not visible at runtime.', rootCause: 'Static probe saw a hidden / conditional button; runtime census skipped.', prevention: 'Runtime census must confirm create buttons before P1 generation.' },
  { key: 'pf-5', pitfall: 'P17 phantom sort cases', symptom: 'Sort cases generated on tables without sortable columns.', rootCause: 'P17 template did not require sort evidence before generating.', prevention: 'P17 generates only when a sortable column is detected.' },
  { key: 'pf-6', pitfall: 'Single-page form opener', symptom: 'Clicking "Create" submits an empty form.', rootCause: 'Opener strategy assumed a List+Create layout.', prevention: 'Detect the form layout; single-page form cases start with field fill.' },
  { key: 'pf-7', pitfall: 'Sidebar emoji labels', symptom: '59% of test points killed by the non-ASCII label filter.', rootCause: 'Global sidebar emoji buttons copied into every page inventory.', prevention: 'Scope element capture to the page content container.' },
  { key: 'pf-8', pitfall: 'Newline label mismatch', symptom: 'Legitimate link cases killed by the executability gate.', rootCause: 'Generator cleaned newlines; label index kept raw labels.', prevention: 'One shared label normalization on both sides.' },
  { key: 'pf-9', pitfall: 'SSO session reuse failure', symptom: 'All cases skip with auth_redirect_to_login.', rootCause: 'SSO session expired between probe and execution.', prevention: 'Precheck validates the SSO session before import; re-login when expired.' },
  // P-Monitor-StageMapVisibility pitfalls (2026-09-02, DealForce run9 lessons)
  { key: 'pf-10', pitfall: 'Case-run report shadowing', symptom: 'Stage Map shows 11 skipped stages / zeros after batch execution — the full run\'s 17-stage data is gone.', rootCause: 'Case-level runs (--case-id / --batch) wrote reports with RunType=NULL and became the "latest" report.', prevention: 'Every report carries RunType (full/case); the Stage Map query filters to full only; the pipeline self-checks visibility after each full run (stage_map_visibility in the report).' },
  { key: 'pf-11', pitfall: 'Debug build skips auto-migrate', symptom: 'EF migration file exists, code compiled, but the DB column is missing at runtime.', rootCause: 'Program.cs only calls Database.Migrate() outside Debug — the service "applied" nothing.', prevention: 'After any EF migration in Debug, apply it manually (or run a Release build) and verify __EFMigrationsHistory contains the new MigrationId.' },
  { key: 'pf-12', pitfall: 'Stale process serves old build', symptom: 'Fix verified in code and rebuilt, but API still behaves like the old version.', rootCause: 'The dotnet process was started before the build — the running dll in memory is the old one.', prevention: 'Gate obs-4: compare process StartTime vs dll LastWriteTime; restart after every rebuild.' },
  { key: 'pf-13', pitfall: 'Migration SQL batch compile error', symptom: 'Migration fails: "Invalid column name" — on a column the migration itself just added.', rootCause: 'ALTER TABLE and an UPDATE referencing the new column were in ONE SQL batch; SQL Server compiles the whole batch upfront.', prevention: 'Split column-adding DDL and backfill DML into separate migrationBuilder.Sql() calls (separate batches).' },
  { key: 'pf-14', pitfall: 'Silent case-funnel drops', symptom: '400+ test points but only ~260 cases; nobody knows where the rest went.', rootCause: 'Drop reasons (whole_case_validation_failed 54, unsupported drag action 2, Add-button fill misjudgment 2) were only discovered by manual funnel analysis.', prevention: 'Gate obs-5: review the pipeline report IMPACT section after every full run — drop counts by reason are part of the launch checklist, not optional reading.' },
  // P-Fix batch 2026-09-11 (task9d, DealForce 35-fail reconciliation)
  { key: 'pf-15', pitfall: 'Generic menu label', symptom: 'Tab/menu "header menu" not found — the menu click fails and every downstream step collapses (cell verifies fail as secondary).', rootCause: 'LLM incremental standardize flattened "Click header menu \'⚙️Configuration\'" to label="header menu"; the runtime menu_item branch locates by label only, and the old guard only caught bare ""/"menu".', prevention: 'batch_standardizer.py keeps a _GENERIC_MENU_LABELS set ("header menu", "nav menu", …) and restores the real menu name from the action text or the hint value. After any standardizer guard upgrade, refresh persisted hints with scripts/ops/hint_refresh_sweep.py.' },
  { key: 'pf-16', pitfall: 'Carry-over hint bypass', symptom: 'A step keeps failing with "Text verify requires non-empty expected text" even after the sweep — the persisted hint stays stale forever.', rootCause: 'In incremental standardize mode, steps NOT covered by the LLM pass were carried over verbatim and skipped _validate_and_fill_hint; a legacy malformed hint (target_type: text with empty expected on a toast verify) survived untouched.', prevention: 'Carried entries now run the SAME guard set as post-merge new hints (menu label, toast degraded form, field_error, …) — validate every persisted entry, not just the LLM-touched ones.' },
  { key: 'pf-17', pitfall: 'Stale polarity contradiction', symptom: 'A "Verify the success message disappears" step is blocked by the negative-guard on every sweep and never canonicalizes to toast form.', rootCause: 'The hint carried a stale top-level expected=false from early polarity handling while its own assertion block said {operator: disappears, expected: true} — the contradiction tripped the negative guard each time.', prevention: 'When top-level expected=false CONTRADICTS the hint\'s own assertion block, the block wins: repair the flag to true, then let canonicalization proceed. An agreeing false stays authoritative.' },
  { key: 'pf-18', pitfall: 'Quality gate silently discards label-less toast hints', symptom: 'DB hint is target_type=toast with {operator: disappears}, yet the run fails with "Text verify requires non-empty expected text" — the toast hint was never used.', rootCause: 'IntentHintLoader.ValidateIntentHintQuality required label OR value on EVERY hint; a toast verify is label-less BY DESIGN (semantics live in the assertion block) → the WHOLE case\'s hints were rejected (all-or-nothing SourceEmpty) and the runtime silently fell back to the TSC skeleton text.', prevention: 'Verify steps whose assertion block carries an operator (or toast targets) are exempt from the label_or_value requirement — added with unit tests. When a persisted hint looks right but execution degrades, FIRST check the [IntentHintLoader] Source=… log line before touching the standardizer.' },
  // P2-InlineEditModel 2026-09-11 (remodel-p2-edit-and-close-fail-ledger, DealForce)
  { key: 'pf-19', pitfall: 'CREATE/EDIT flow confusion', symptom: 'All 13 Update-Entity (P2) privileged cases fail at verify ("Cell text mismatch") — the edit fill targets the CREATE-only input ("New client option…"), which is runtime-disabled in the edit state, so no edit request ever fires.', rootCause: 'The P2 template assumed page-level Edit → top create-input → page Save, but the app\'s real edit flow is row-inline (row Edit → row-anchored input → row-level Save/Cancel). The earlier "runtime_confirmed" write claim was a weak-verify artifact: a negative verify ("no row contains token") passes vacuously when the write never landed (403).', prevention: 'Model EDIT flows from a live row-edit-state probe (notes/dealforce/harness/_p40_dict_rowedit_probe.json): P2 now has an edit_inline dual mode (scenario_router._EDIT_INLINE_PAGES) — fill by census column on the row-anchored input + row-level Save; the CREATE input may appear only in CREATE scenarios. Evidence: notes/dealforce/harness/_p2_inline_rerun_report.json + permission matrix dealforce.json v2.2 (DictionaryPage probed_readonly_403, needs_role_evidence).' },
];

// Section 5: specs vs checklists methodology comparison
const SPECS_VS_CHECKLIST = [
  {
    key: 'spec',
    label: 'Specs — post-hoc review',
    points: [
      'Written AFTER the bug is fixed — answers "how we fixed this bug"',
      'Read once during review, then forgotten',
      'New project onboarding never re-reads old specs',
      'The same bug family reappears in the next project',
    ],
  },
  {
    key: 'checklist',
    label: 'Checklist — pre-emptive gate',
    points: [
      'Runs BEFORE every launch — answers "what must be verified before launch"',
      'Each item is a binary gate — pass, or block the launch',
      'Every new project inherits ALL past lessons for free',
      'A bug family can only ever be paid for once',
    ],
  },
];

// ─── Component ───────────────────────────────────────────────────────
export default function NewProjectOnline() {
  const [activeTab, setActiveTab] = useState('overview');

  // Tab 15 — onboarding checklist interactive checkboxes (per-item check state)
  const [onboardingChecks, setOnboardingChecks] = useState<Record<string, boolean>>({});
  const toggleOnboardingCheck = (key: string) => {
    setOnboardingChecks((prev) => ({ ...prev, [key]: !prev[key] }));
  };
  const totalOnboardingChecks = CHECKLIST_STAGES_DATA.reduce((sum, s) => sum + s.items.length, 0);
  const doneOnboardingChecks = CHECKLIST_STAGES_DATA.reduce(
    (sum, s) => sum + s.items.filter((i) => onboardingChecks[i.key]).length,
    0
  );
  // -1 means every stage is complete → Steps renders all stages as finish
  const currentOnboardingStage = CHECKLIST_STAGES_DATA.findIndex(
    (s) => !s.items.every((i) => onboardingChecks[i.key])
  );

  return (
    <div className={styles.container}>
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        type="card"
        size="large"
        items={[
          // ─── Tab 1: Overview ───────────────────────────────────────
          {
            key: 'overview',
            label: (<span><RocketOutlined /> 1. Overview</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Hero */}
                <div className={styles.hero}>
                  <div className={styles.heroInner}>
                    <div className={styles.heroBadge}>
                      <i className="fas fa-rocket" style={{ color: '#1890ff' }} /> OneForma Case Study · Shipped 2026-07-03
                    </div>
                    <h1 className={styles.heroTitle}>New Project Onboarding</h1>
                    <div className={styles.heroSubtitle}>
                      From Zero to First Passing Test Case in 7 Steps
                    </div>
                    <p className={styles.heroDesc}>
                      This guide walks a brand-new project owner through the entire onboarding journey.
                      Real case: <strong>OneForma</strong> (ch-stg-web.oneforma2.com) — 17 pages probed,
                      4 executors wired to fast-path, run time <strong>9s → 1.5s</strong> per locator (6x speedup).
                      Audience: <strong>1 Product Manager + 2 Business Analysts</strong>. After reading, you can
                      confidently onboard the next project end-to-end.
                    </p>
                    <div className={styles.heroMetaRow}>
                      <span className={`${styles.tag} ${styles.tagBlue}`}>
                        <i className="fas fa-clock" /> ~50-60 min total (+5-10 min for ontology, 3-5 min if docs uploaded)
                      </span>
                      <span className={`${styles.tag} ${styles.tagGreen}`}>
                        <i className="fas fa-users" /> 1 PM · 2 BA · 1 Dev · 1 QA
                      </span>
                      <span className={`${styles.tag} ${styles.tagPurple}`}>
                        <i className="fas fa-bolt" /> 6x runtime speedup
                      </span>
                      <span className={`${styles.tag} ${styles.tagOrange}`}>
                        <i className="fas fa-shield-alt" /> 100% backward compatible
                      </span>
                      <span className={`${styles.tag} ${styles.tagMagenta}`}>
                        <i className="fas fa-check-circle" /> 17/17 pages captured
                      </span>
                    </div>
                  </div>
                </div>

                {/* Pipeline */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <AimOutlined style={{ color: '#1677ff' }} /> The 7-Step Smooth Pipeline
                  </Title>
                  <Paragraph type="secondary">
                    Every new project follows this exact sequence. Steps 1, 2, 5 &amp; 7 are human-driven;
                    Steps 3-4 are mostly automated. <Text strong>Step 2 — Configure Ontology</Text>
                    (NEW v3): 5-10 min user input provides business context (entity hierarchy, naming,
                    core flows) that source code cannot express. The heart is{' '}
                    <Text strong>Step 4 — Probe</Text>: it captures where forms / tables / buttons live
                    on the page, so the runtime never has to guess. <Text strong>Step 5 — Sample
                    Recording</Text> (v2): user "coaches" the system by recording 1-2 typical operations,
                    seeding <Text code>recording.gen.yaml</Text> with ground-truth selectors.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>{PIPELINE_DIAGRAM}</pre>
                </Card>

                {/* 7 steps as cards */}
                <Card title={<span><ToolOutlined /> The 7 Steps in Detail</span>}>
                  <Space direction="vertical" size="middle" style={{ width: '100%' }}>
                    {ONBOARDING_STEPS.map((s) => (
                      <Card key={s.step} size="small" type="inner" style={{ borderLeft: `4px solid ${s.color}` }}>
                        <Space align="start" size="middle">
                          <div style={{
                            width: 40, height: 40, borderRadius: '50%', background: s.color,
                            color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center',
                            fontSize: 18, flexShrink: 0,
                          }}>
                            {s.icon}
                          </div>
                          <div style={{ flex: 1 }}>
                            <Space size="small" style={{ marginBottom: 4 }}>
                              <Text strong>Step {s.step}: {s.title}</Text>
                              <Tag color={s.color}>{s.role}</Tag>
                            </Space>
                            <Paragraph style={{ marginBottom: 4 }}>{s.description}</Paragraph>
                            <Text type="secondary" style={{ fontSize: 12 }}>
                              <CheckOutlined /> Deliverable: {s.deliverable}
                            </Text>
                          </div>
                        </Space>
                      </Card>
                    ))}
                  </Space>
                </Card>

                {/* Role matrix */}
                <Card title={<span><TeamOutlined /> Who Does What — Role Matrix (RACI)</span>}>
                  <Paragraph type="secondary">
                    Clear division of labor. PM owns project decisions, BAs own business knowledge,
                    Dev owns code wiring, QA owns verification.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={ROLE_MATRIX}
                    rowKey="task"
                    columns={[
                      { title: 'Task', dataIndex: 'task', key: 'task' },
                      {
                        title: 'PM', dataIndex: 'pm', key: 'pm', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#fa8c16" /> : <Text type="secondary">—</Text>,
                      },
                      {
                        title: 'BA #1', dataIndex: 'ba1', key: 'ba1', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#1890ff" /> : <Text type="secondary">—</Text>,
                      },
                      {
                        title: 'BA #2', dataIndex: 'ba2', key: 'ba2', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#1890ff" /> : <Text type="secondary">—</Text>,
                      },
                      {
                        title: 'Dev', dataIndex: 'dev', key: 'dev', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text>,
                      },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 2: Architecture ────────────────────────────────────
          {
            key: 'architecture',
            label: (<span><NodeIndexOutlined /> 2. Architecture</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Convergence snapshot — single visible status line */}
                <Alert
                  type="success"
                  showIcon
                  message="Convergence snapshot 2026-08-06 (pipeline-verified)"
                  description={(
                    <span>
                      <Text strong>529 cases</Text> generated, <Text strong>511/529</Text> passed dry_run (96.6%),
                      <Text strong> 529/529</Text> semantic audit, hallucination <Text strong>0</Text>,
                      URL nav <Text strong>0</Text>, page utilization <Text strong>6/16</Text>,
                      executor templates <Text strong>4/4</Text>.
                      CP convergence: <Text strong>9/9 confirmed</Text> (CP1 guarded, CP2 FIXED +
                      pipeline-verified, CP3 CONVERGENT 4/4 templates, CP4 CONVERGENT byte-identical
                      script_builder, CP5 FIXED + pipeline-verified, CP6 pipeline-verified,
                      CP7 no divergence, CP8 pipeline-verified, CP9 design boundary).
                    </span>
                  )}
                />

                {/* ── Architecture Evolution (v1 → v2 → v3+) ── */}
                <Card
                  title={(
                    <span>
                      <HistoryOutlined style={{ color: '#0891b2' }} /> Architecture Evolution
                      <Tag color="cyan" style={{ marginLeft: 8, fontSize: 11 }}>v1 → v2 → v3+</Tag>
                    </span>
                  )}
                >
                  <Paragraph type="secondary">
                    How the semantic layer evolved. Readers see evolution <Text strong>first</Text> so the
                    current three-in-one design makes sense in historical context.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.6, color: '#0891b2' }}>{`v1 (legacy)        →  v2 (fast-path)         →  v3+ (current)
action text        →  snapshot injected       →  three-in-one semantic layer
→ script_builder      into 4 templates          (intent_hint + snapshot + template)
   text parsing        → fast-path lookup         → script_builder as CONSUMER`}</pre>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="v2 fast-path is preserved inside v3"
                    description="v2 fast-path is preserved inside v3 as the 'snapshot' leg of the three-in-one. The existing fast-path diagram below is still accurate — it is one of the three legs."
                  />
                </Card>

                {/* ── Three-in-One Semantic Layer Architecture ── */}
                <Card
                  title={(
                    <span>
                      <ClusterOutlined style={{ color: '#7c3aed' }} /> Three-in-One Semantic Layer Architecture
                      <Tag color="purple" style={{ marginLeft: 8, fontSize: 11 }}>current</Tag>
                    </span>
                  )}
                >
                  <Paragraph type="secondary">
                    The current semantic layer is three-in-one: <Text strong>intent_hint</Text> (what to do),
                    <Text strong> snapshot</Text> (where it is), and <Text strong>template</Text> (how to do it).
                    The <Text code>script_builder</Text> is a CONSUMER of these three, not a parser.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.55, color: '#581c87' }}>{`┌─ Three-in-One Semantic Layer ──────────────────────────────┐
│                                                              │
│  intent_hint          snapshot           template           │
│  (what to do)         (where it is)      (how to do it)     │
│       │                    │                   │             │
│       └────────┬───────────┘                   │             │
│                ↓                               │             │
│         script_builder  ←──────────────────────┘             │
│         (CONSUMER, not parser)                                │
│                                                              │
│  When intent_hint present: script_builder reads              │
│    intent_hint.action / target.semantic_locator              │
│  When intent_hint missing: degrades to text parsing          │
└──────────────────────────────────────────────────────────────┘`}</pre>
                  <Paragraph style={{ marginTop: 12 }}>
                    <Text code>script_builder</Text> reads <Text code>intent_hint.action</Text> /{' '}
                    <Text code>target.semantic_locator</Text> to generate Playwright code. When intent_hint
                    is missing, it degrades to action-text parsing. The contract:{' '}
                    <Text strong>intent_hint is the PRIMARY input, text is the FALLBACK.</Text>
                  </Paragraph>
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Two-timeline note — why embedding 0% is NOT the gap"
                    description={(
                      <span>
                        The <Text strong>harness pipeline</Text> generates <Text code>cases_master</Text>{' '}
                        WITHOUT intent_hint (by design — matches execution schema); the{' '}
                        <Text strong>execution process</Text> re-generates intent_hint via the Standardize
                        LLM at runtime. The gap is <Text strong>NOT</Text> &ldquo;embedding 0%&rdquo; but{' '}
                        <Text strong>&ldquo;CP1-CP9 knowledge consistency&rdquo;</Text> (see Convergence
                        Points section below).
                      </span>
                    )}
                  />
                </Card>

                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <CloudServerOutlined style={{ color: '#1677ff' }} /> 3-Tier Service Architecture
                  </Title>
                  <Paragraph type="secondary">
                    The platform runs 3 services. All must be online for tests to run. Ports are
                    fixed: <Text code>5173</Text> (frontend), <Text code>5001</Text> (backend),
                    <Text code>8002</Text> (MCP).
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>{ARCH_DIAGRAM}</pre>
                </Card>

                <Card title={<span><FileTextOutlined /> File Structure Map</span>}>
                  <Paragraph type="secondary">
                    Where everything lives. Star (★) marks files touched when onboarding a new project.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{FILE_STRUCTURE}</pre>
                </Card>

                {/* ── Skeleton Responsibility Map (PM/BA-facing summary) ── */}
                <Card
                  title={(
                    <span>
                      <BranchesOutlined style={{ color: '#fa8c16' }} /> Skeleton Responsibility Map
                      <Tag color="orange" style={{ marginLeft: 8, fontSize: 11 }}>PM/BA summary</Tag>
                    </span>
                  )}
                >
                  <Paragraph type="secondary">
                    Which parts of the skeleton are shared (free for new projects) and which parts each
                    new project must build itself.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    rowKey="layer"
                    dataSource={[
                      {
                        key: 'platform',
                        layer: 'Platform runtime (shared)',
                        covers: 'ClosedLoop, L1Verify, recording, search noise filter',
                        benefit: '✅ Automatic — shared layer, all projects benefit',
                      },
                      {
                        key: 'generator',
                        layer: 'Case generator (per-project)',
                        covers: 'No URL nav, no hallucinated verify, correct test_points path',
                        benefit: '⚠️ Re-implement per project — generator is project-specific',
                      },
                    ]}
                    columns={[
                      {
                        title: 'Layer',
                        dataIndex: 'layer',
                        key: 'layer',
                        width: 220,
                        render: (v: string) => <Text strong>{v}</Text>,
                      },
                      {
                        title: 'What it covers',
                        dataIndex: 'covers',
                        key: 'covers',
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text>,
                      },
                      {
                        title: 'New project benefit',
                        dataIndex: 'benefit',
                        key: 'benefit',
                        width: 320,
                        render: (v: string) => <Text style={{ fontSize: 12 }}>{v}</Text>,
                      },
                    ]}
                  />
                  <Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0, fontSize: 12 }}>
                    Runtime behavior is shared; case generation logic is per-project. New projects must
                    write their own generator (or reuse the testing_coworker generator as a template).
                  </Paragraph>
                </Card>

                <Card title={<span><LoginOutlined /> Login Routing — Domain → Strategy</span>}>
                  <Paragraph type="secondary">
                    How the platform knows how to log in. The <Text code>LoginRouter</Text> inspects
                    the target URL's hostname and dispatches to the matching login strategy.
                    OneForma's strategy supports email + password + TOTP OTP (auto-generated).
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#389e0d' }}>{LOGIN_ROUTING_DIAGRAM}</pre>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Why SuperAdmin?"
                    description="OneForma has 5 modules (PROJECT, RECRUITMENT, PAYMENTS, ADMINISTRATION, TASKS) with role-based access. A regular account only sees a subset → probe misses pages → snapshot incomplete. test_superadmin@centific.com sees all 17 pages → snapshot covers the full app."
                  />
                </Card>

                {/* ── Convergence Points (Two-Timeline Knowledge Consistency) ──
                  Per 初心: harness pipeline (build time) and execution process
                  (run time) are two different timelines. Knowledge at each
                  semantic layer MUST be consistent across timelines. This
                  section documents the Four Convergence Points (CP1-CP4) and
                  is EXTENSIBLE — future discoveries append to
                  CONVERGENCE_DISCOVERIES so the section grows over time. */}
                <Card
                  title={(
                    <span>
                      <SafetyCertificateOutlined style={{ color: '#7c3aed' }} />{' '}
                      Convergence Points — Two-Timeline Knowledge Consistency
                      <Tag color="purple" style={{ marginLeft: 8, fontSize: 11 }}>初心 · Core Framework</Tag>
                    </span>
                  )}
                >
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginBottom: 16 }}
                    message="Core Insight — LLM judgment ↔ harness generation"
                    description={(
                      <span>
                        The <Text strong>harness pipeline</Text> (build time) and the{' '}
                        <Text strong>execution process</Text> (run time) are{' '}
                        <Text strong>two different timelines</Text>. New projects run the harness
                        pipeline once, then ship the cases for execution. The execution process
                        relies on <Text strong>LLM judgment</Text> (prompts + templates) to
                        re-generate intent_hint at runtime — it does NOT read harness-side
                        intent_hints.json. Therefore: <Text strong>if the prompts/templates the LLM
                        uses diverge from what the harness assumed</Text>, intent_hint will be wrong
                        <Text strong> even if the harness was right</Text>. This is the central
                        convergence question. Convergence is <Text strong>NOT</Text> &ldquo;embed
                        intent_hint into cases_master&rdquo; (that violates two-timeline design);
                        convergence <Text strong>IS</Text> &ldquo;verify CP1-CP9 knowledge
                        consistency across timelines&rdquo;.
                      </span>
                    )}
                  />

                  {/* Nine Convergence Points table — Core Four (schema) + Extended Five (process) */}
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={CONVERGENCE_POINTS}
                    rowKey="cp"
                    style={{ marginBottom: 16 }}
                    columns={[
                      {
                        title: 'CP',
                        dataIndex: 'cp',
                        key: 'cp',
                        width: 60,
                        render: (v: string) => <Text strong style={{ color: '#7c3aed' }}>{v}</Text>,
                      },
                      {
                        title: 'Group',
                        dataIndex: 'group',
                        key: 'group',
                        width: 90,
                        render: (v: string) => (
                          <Tag color={v === 'core' ? 'blue' : 'purple'} style={{ fontSize: 10 }}>
                            {v === 'core' ? 'Schema' : 'Process'}
                          </Tag>
                        ),
                      },
                      {
                        title: 'Convergence Point',
                        dataIndex: 'title',
                        key: 'title',
                        render: (v: string) => <Text strong>{v}</Text>,
                      },
                      {
                        title: 'Harness prepares (怎么准备)',
                        dataIndex: 'harnessPrepares',
                        key: 'harnessPrepares',
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text>,
                      },
                      {
                        title: 'Execution sediments (怎么沉淀)',
                        dataIndex: 'executionSediments',
                        key: 'executionSediments',
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text>,
                      },
                      {
                        title: 'Status',
                        dataIndex: 'statusLabel',
                        key: 'statusLabel',
                        width: 170,
                        render: (v: string, record: { status: string }) => (
                          <Tag color={record.status === 'guarded' ? 'green' : 'orange'} style={{ fontSize: 11 }}>
                            {v}
                          </Tag>
                        ),
                      },
                    ]}
                  />

                  {/* CP1 deep-dive — the LLM judgment ↔ harness generation fusion point */}
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginBottom: 16 }}
                    message="CP1 deep-dive — the LLM judgment ↔ harness generation fusion point"
                    description={(
                      <span>
                        At execution time, the <Text code>01-StandardizeTestSteps-System.txt</Text>{' '}
                        prompt instructs the LLM to parse natural-language steps into intent_hint
                        JSON. The <Text code>intent_models.py</Text> Pydantic schema enforces the
                        field contract (with <Text code>extra=&quot;forbid&quot;</Text>). If the
                        harness-side <Text code>intent_hints.json</Text> or{' '}
                        <Text code>scenario_templates._step()</Text> schema documents fields the
                        execution schema rejects — or omits fields the execution schema requires —
                        the LLM silently drops or mis-parses intent_hint. <Text strong>This is
                        already guarded</Text> by the Step 4.8 regression test
                        (<Text code>test_intent_models.py</Text> +{' '}
                        <Text code>test_plan_b_chained_locator.py</Text> +{' '}
                        <Text code>test_plan_b_button_container_anchor.py</Text>), which must run
                        after ANY change to prompts or schema.
                      </span>
                    )}
                  />

                  {/* CP1-CP9 detail: 怎么准备 ↔ 怎么沉淀 ↔ 那里等你 */}
                  <Collapse
                    ghost
                    items={CONVERGENCE_POINTS.map((cp) => ({
                      key: cp.cp,
                      label: (
                        <span>
                          <Text strong style={{ color: '#7c3aed' }}>{cp.cp}</Text> — {cp.title}
                        </span>
                      ),
                      children: (
                        <div>
                          <Paragraph style={{ marginBottom: 8 }}>
                            <Text strong style={{ color: '#7c3aed' }}>那里等你 (where they meet): </Text>
                            {cp.whereTheyMeet}
                          </Paragraph>
                          <Paragraph style={{ marginBottom: 4 }}>
                            <Text type="secondary">怎么准备 (harness prepares): </Text>
                            <Text code>{cp.harnessPrepares}</Text>
                          </Paragraph>
                          <Paragraph style={{ marginBottom: 0 }}>
                            <Text type="secondary">怎么沉淀 (execution sediments): </Text>
                            <Text code>{cp.executionSediments}</Text>
                          </Paragraph>
                        </div>
                      ),
                    }))}
                  />

                  {/* Extensible discoveries timeline */}
                  <div style={{ marginTop: 16, padding: '14px 16px', background: '#faf5ff', borderRadius: 10, border: '1px dashed #c4b5fd' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                      <BulbOutlined style={{ color: '#7c3aed' }} />
                      <Text strong style={{ color: '#581c87' }}>
                        Convergence Discoveries Log (extensible — append new findings here)
                      </Text>
                    </div>
                    {CONVERGENCE_DISCOVERIES.length === 0 ? (
                      <Text type="secondary" style={{ fontSize: 12, fontStyle: 'italic' }}>
                        No discoveries logged yet. When a cross-timeline inconsistency is found
                        (e.g., &ldquo;harness probes &lsquo;Test Case Library&rsquo; but audit_dom
                        sees &lsquo;TestCase Library&rsquo;&rdquo;), append an entry to the{' '}
                        <Text code>CONVERGENCE_DISCOVERIES</Text> array above with: date, CP id,
                        finding, root cause, fix, status. This keeps the section growing so we
                        &ldquo;共通的收敛前行&rdquo; — converge and move forward together.
                      </Text>
                    ) : (
                      <Timeline
                        items={CONVERGENCE_DISCOVERIES.map((d) => ({
                          color: d.status === 'fixed' ? 'green' : d.status === 'investigating' ? 'blue' : 'red',
                          children: (
                            <div>
                              <Text strong>[{d.cp}] {d.finding}</Text>
                              <br />
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                {d.date} · Root cause: {d.rootCause} · Fix: {d.fix} ·{' '}
                                <Tag color={d.status === 'fixed' ? 'green' : d.status === 'investigating' ? 'blue' : 'red'} style={{ fontSize: 10 }}>
                                  {d.status}
                                </Tag>
                              </Text>
                            </div>
                          ),
                        }))}
                      />
                    )}
                  </div>
                </Card>

                {/* CP10: Harness ↔ Executor Consistency
                  harness and runtime are two independent systems — each
                  works on its own, neither reads the other's files directly.
                  "Highly consistent action" is achieved through aligned
                  document conventions: Pydantic schema + Standardize prompt.
                  runtime does NOT assume harness has run; it must work
                  standalone. */}
                <Card
                  title={(
                    <span>
                      <DeploymentUnitOutlined style={{ color: '#0d6efd' }} />{' '}
                      CP10: Harness ↔ Executor Consistency
                      <Tag color="blue" style={{ marginLeft: 8, fontSize: 11 }}>Boundary · Schema · Drift</Tag>
                    </span>
                  )}
                >
                  <Space direction="vertical" style={{ width: '100%' }} size="middle">
                    <Alert
                      type="info"
                      showIcon
                      message="Harness ↔ Executor Consistency Boundary"
                      description="harness 和 runtime 是两个独立系统，各干各的，互不直接读取对方文件。'高度行动一致'通过对齐文档约定实现：Pydantic schema + Standardize prompt。runtime 不假设 harness 已跑过，必须能独立工作。"
                    />

                    <Card title="P0: Field-Level Breakpoint Fixes (8 items)" size="small">
                      <Descriptions column={1} size="small">
                        <Descriptions.Item label="1. target.type=row → cell">
                          Generator emits <Text code>target.type="cell"</Text> + <Text code>semantic_locator.row="first"</Text> (not "row")
                        </Descriptions.Item>
                        <Descriptions.Item label="2. container_anchor.first_column → heading">
                          Uses existing <Text code>heading</Text> field (reduces schema drift)
                        </Descriptions.Item>
                        <Descriptions.Item label="3. assertion.type">
                          <Text code>verify_runtime.py.tpl</Text> reads <Text code>assertion.type</Text> (not deprecated <Text code>target.verify_type</Text>)
                        </Descriptions.Item>
                        <Descriptions.Item label="4. target.type=menu → menu_item">
                          Navigate steps emit <Text code>target.type="menu_item"</Text>
                        </Descriptions.Item>
                        <Descriptions.Item label="5. action=click → navigate">
                          Navigate steps emit <Text code>action="navigate"</Text> (not "click")
                        </Descriptions.Item>
                        <Descriptions.Item label="6. wait_navigation">
                          Navigate steps emit <Text code>wait_navigation=true</Text>
                        </Descriptions.Item>
                        <Descriptions.Item label="7. measure-row fix">
                          <Text code>_TBODY_TR_SEL → _TBODY_TR_NO_MEASURE_SEL</Text> — excludes antd Table measure-row (height=0)
                        </Descriptions.Item>
                        <Descriptions.Item label="8. AutoJob session path">
                          Audit confirmed per-case McpProtocolClient is correctly used in AutoJob path
                        </Descriptions.Item>
                      </Descriptions>
                    </Card>

                    <Card title="P1: File-Level Consistency Audit (38 artifacts)" size="small">
                      <Text>37+ harness artifacts audited for runtime consumption status:</Text>
                      <Row gutter={16} style={{ marginTop: 12 }}>
                        <Col span={6}><Statistic title="Aligned" value={4} valueStyle={{ color: '#3f8600' }} /></Col>
                        <Col span={6}><Statistic title="Partial" value={3} valueStyle={{ color: '#faad14' }} /></Col>
                        <Col span={6}><Statistic title="Generated-Not-Consumed" value={31} valueStyle={{ color: '#ff4d4f' }} /></Col>
                        <Col span={6}><Statistic title="Consumed-Not-Generated" value={0} valueStyle={{ color: '#3f8600' }} /></Col>
                      </Row>
                      <Alert
                        type="warning"
                        showIcon
                        style={{ marginTop: 12 }}
                        message="6 audit-strategy artifacts should be consumed by runtime"
                        description="element_registry.json, operation_registry.json, business_rules.json, constraint_registry.json, locator_assignments.json, template_extensions/manifest.json — integration is runtime-side spec scope, not harness boundary"
                      />
                    </Card>

                    <Card title="P2: Schema Drift Detection" size="small">
                      <Descriptions column={1} size="small">
                        <Descriptions.Item label="Pydantic (source of truth)">
                          <Text code>intent_models.py</Text> — IntentHint.model_json_schema()
                        </Descriptions.Item>
                        <Descriptions.Item label="JSON Schema file">
                          <Text code>intent_hint.schema.json</Text> — auto-exported from Pydantic
                        </Descriptions.Item>
                        <Descriptions.Item label="C# Mirror">
                          <Text code>IntentHintSchema.Generated.cs</Text> — auto-generated, drift_risk=high
                        </Descriptions.Item>
                        <Descriptions.Item label="Standardize Prompt">
                          <Text code>01-StandardizeTestSteps-System.txt</Text> — manual sync, drift_risk=high
                        </Descriptions.Item>
                      </Descriptions>
                    </Card>

                    <Card title="P0+P6 Paired Constraint" size="small">
                      <Alert
                        type="warning"
                        showIcon
                        message="P0 (harness generator) and P6 (Standardize prompt) MUST be paired"
                        description={(
                          <div>
                            <p>• P0 修改的是 harness generator，让 harness 生成正确的 intent_hint</p>
                            <p>• 但 runtime 不假设 harness 跑过——case 可能没有 harness 预生成的 intent_hint</p>
                            <p>• runtime 的 Standardize LLM 会现场生成 intent_hint</p>
                            <p>• 所以 P6 必须改 Standardize prompt，让 LLM 现场生成时也产出与 P0 一致的字段</p>
                            <p>• <strong>只有 P0 没有 P6</strong> → harness 跑过的 case 正确，没跑过的 case 还会错</p>
                            <p>• <strong>只有 P6 没有 P0</strong> → 没跑 harness 的 case 正确，跑过的 case 被 harness 覆盖回错误版本</p>
                          </div>
                        )}
                      />
                    </Card>
                  </Space>
                </Card>
              </Space>
            ),
          },

          // ─── Tab 3: Step-by-Step Guide ─────────────────────────────
          {
            key: 'steps',
            label: (<span><ToolOutlined /> 3. Step-by-Step</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Step 1 */}
                <Card title={<span><GlobalOutlined style={{ color: '#1890ff' }} /> Step 1 — Register Project URL (PM)</span>}>
                  <Paragraph>
                    PM provides a reachable environment URL and an admin-level account.
                    For OneForma, the credentials live in the <Text code>AgentAccountSecret</Text> DB table:
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`AccountName:        test_superadmin@centific.com
Role:               SuperAdmin (sees all 5 modules)
Environment:        UAT (ch-stg-web.oneforma2.com)
Secret:             ******** (password, stored encrypted)
ExtensionSecret:    ******** (TOTP seed for OTP auto-generation)
HomePageURL:        https://ch-stg-web.oneforma2.com`}</pre>
                  <Alert type="success" showIcon message="OneForma is already registered — no action needed for this step." />
                </Card>

                {/* Step 2 — Configure Ontology (NEW v3, P1-E) */}
                <Card title={<span><BranchesOutlined style={{ color: '#0891b2' }} /> Step 2 — Configure Ontology (User, 5-10 min, NEW v3)</span>}>
                  <Paragraph type="secondary">
                    <Text strong>NEW in v3 (P1-E).</Text> Provide business context that source code cannot
                    express: <Text strong>entity hierarchy</Text> (which page depends on which parent),
                    <Text strong> test data naming</Text> (prefix + unique_strategy), and
                    <Text strong> core flows</Text> (which flows matter most, Pareto-ranked). Every field is
                    pre-filled via <Text code>GET /api/ontology/infer</Text> — user only confirms or
                    corrects. Saved to <Text code>config/scan_profiles/{'{project}'}.ontology.yaml</Text> via
                    <Text code>POST /api/ontology/save</Text>.
                  </Paragraph>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message="Why this step matters"
                    description={(
                      <span>
                        Source code captures 90% of information, but 3 things source cannot say:
                        (1) business entity relationships (Suite contains Case? Project contains Suite?),
                        (2) test data naming conventions (is &quot;AutoTest&quot; a prefix? is <Text code>{'{timestamp}'}</Text> the unique format?),
                        (3) which pages are &quot;core flows&quot; (user&apos;s most common path).
                        Ontology is the structured translation of what the user already knows — 5-10 min one-time investment, reused forever.
                      </span>
                    )}
                  />
                  {/* Interactive 4-section guided UI — pre-filled via API */}
                  <OntologyConfigStep project="oneforma" />
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Skip option = degraded mode"
                    description="If user skips ontology, ontology_inference.py runs silently, infers what it can, defaults the rest, and logs WARNING. Pipeline continues with inferred values (functional but degraded)."
                  />
                </Card>

                {/* Step 3 (was Step 2) */}
                <Card title={<span><LoginOutlined style={{ color: '#52c41a' }} /> Step 3 — Configure Login Strategy (Dev)</span>}>
                  <Paragraph>
                    Verify <Text code>LoginRouter</Text> routes <Text code>ch-stg-web.oneforma2.com</Text> to
                    <Text code> OneFormaLoginStrategy</Text>. The strategy already exists — see the routing diagram in
                    the Architecture tab.
                  </Paragraph>
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 8 }}
                    message="Known pitfall — DASHBOARD_INDICATORS selector drift"
                    description={(
                      <span>
                        The original <Text code>OneFormaLoginStrategy._wait_for_dashboard</Text> waited for
                        <Text code> ofb-*</Text> class selectors. OneForma redesigned to <Text code>ofmain-*</Text> →
                        strategy reported "login failed" but URL was already on dashboard. <strong>Fix:</strong> do_login
                        exception handler now checks URL — if it has left <Text code>/login</Text> or <Text code>/mfa</Text>,
                        login is considered successful.
                      </span>
                    )}
                  />
                </Card>

                {/* Step 4 — Probe (was Step 3) */}
                <Card title={<span><ScanOutlined style={{ color: '#722ed1' }} /> Step 4 — Probe 17 Pages (Auto, the heart)</span>}>
                  <Paragraph type="secondary">
                    Run the probe script. It auto-logs in via the strategy above, then visits each of 17 pages
                    and runs DOM detection JavaScript. Output: <Text code>oneforma.gen.yaml</Text> + 46 DB rows.
                  </Paragraph>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 8, marginBottom: 8 }}
                    message="NEW in v3: Probe reads ontology.entity_hierarchy (from Step 2)"
                    description="Parent-page guards (e.g., 'Select Suite first') are now marked as preconditions during probe — they become precondition steps in case_generator, not runtime surprises."
                  />
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#722ed1' }}>{PROBE_FLOW_DIAGRAM}</pre>
                  <Paragraph style={{ marginTop: 12 }}>
                    <Text strong>Command:</Text>
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`cd CN_Digital_AITesting_MCPPlaywrightCMP
python scripts/probes/probe_oneforma_auto.py --all`}</pre>
                  <Paragraph style={{ marginTop: 12 }}>
                    <Text strong>Result (OneForma case, 2026-07-03):</Text>
                  </Paragraph>
                  <Timeline
                    items={[
                      { color: 'green', children: 'Auto-login via OneFormaLoginStrategy (test_superadmin@centific.com + TOTP OTP)' },
                      { color: 'green', children: '17/17 pages navigated, framework detected: OneForma (ElementUI + ofmain-* layer)' },
                      { color: 'green', children: 'Form selector verified: .el-form / .el-input__inner / .el-form-item__label' },
                      { color: 'green', children: 'Table selector verified: .el-table / .el-table__body tr / .el-table__body td' },
                      { color: 'green', children: 'Menu selector discovered: .ofmain-dropdown__default (custom, not Element UI standard)' },
                      { color: 'green', children: 'oneforma.gen.yaml written (project-level single snapshot)' },
                      { color: 'green', children: 'DB: 46 rows inserted (page + table + form × 17 pages, 2 deduped)' },
                    ]}
                  />
                </Card>

                {/* Step 5 — Sample Recording (was Step 4, NEW v2) */}
                <Card title={<span><VideoCameraOutlined style={{ color: '#eb2f96' }} /> Step 5 — Sample Recording (User, 5 min, NEW v2)</span>}>
                  <Paragraph type="secondary">
                    <Text strong>NEW in v2.</Text> After probe captures the static snapshot, the user
                    "coaches" the system by recording 1-2 typical operations. This seeds
                    <Text code> recording.gen.yaml</Text> with ground-truth selectors and
                    <Text code> behavior_params</Text> (observed timeouts, popup selectors) that
                    probe cannot detect. The system also runs cold-hot consistency check — stale
                    probe selectors are flagged and replaced.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#eb2f96' }}>{RECORDING_SAMPLE_STEP_DIAGRAM}</pre>
                  <Paragraph style={{ marginTop: 12 }}>
                    <Text strong>What the user does:</Text>
                  </Paragraph>
                  <Timeline
                    items={[
                      { color: 'pink', children: 'System prompts: "Please record 1-2 typical operations (e.g., login, create entity)"' },
                      { color: 'pink', children: 'User operates the browser normally (fill form, click button, navigate menu)' },
                      { color: 'pink', children: 'JS listener (via page.expose_function + CDP, CSP-safe) captures 20+ element features' },
                      { color: 'pink', children: 'NLConverter produces 4 layers: NL steps + IntentHint + selector_hints + action_pattern' },
                      { color: 'pink', children: 'Selector hints written to {project}.recording.gen.yaml (initial seed)' },
                      { color: 'pink', children: 'Cold-hot consistency check runs: stale probe selectors flagged + _audit_trail written' },
                    ]}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Why this step matters"
                    description={(
                      <span>
                        Probe is <Text strong>cold-start</Text> (static, one-time, may miss dynamic elements).
                        Recording is <Text strong>hot-update</Text> (live, ground truth, always the latest successful operation).
                        By seeding <Text code>recording.gen.yaml</Text> on day 1, the project has ground-truth
                        selectors from the start — not waiting for case failures to accumulate them.
                        Config_loader 3-layer merge: <Text code>{'recording.gen.yaml > {project}.yaml > {project}.gen.yaml'}</Text>.
                      </span>
                    )}
                  />
                </Card>

                {/* Step 6 — Wire fast-path (was Step 5) */}
                <Card title={<span><ThunderboltOutlined style={{ color: '#fa8c16' }} /> Step 6 — Wire Fast-Path into 4 Templates (Dev)</span>}>
                  <Paragraph type="secondary">
                    For each of the 4 executors (form / table / page / modal), make 2 edits:
                  </Paragraph>
                  <Collapse
                    items={[
                      {
                        key: '1',
                        label: 'Edit 1 — Template (.py.tpl): add placeholder + FAST-PATH block',
                        children: (
                          <Space direction="vertical" size="small">
                            <Text>At the top of the template, after <Text code>_intent = _json.loads(...)</Text>:</Text>
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`# P1 Fast-path: semantic snapshot (injected by OneFormaFormExecutor)
_semantic_snapshot = _json.loads('__SEMANTIC_SNAPSHOT_JSON__')`}</pre>
                            <Text>At the top of <Text code>_locate_form()</Text> (or _locate_table / _locate_button / _locate_modal):</Text>
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`# P1 Fast-path: use semantic_snapshot if available
_snap_form = _semantic_snapshot.get("form", {})
if _snap_form:
    try:
        _container_sel = _snap_form.get("container")  # ".el-form"
        if _container_sel:
            _container = page.locator(_container_sel).first
            if await _container.is_visible(timeout=500):
                return ("snapshot-form", _container)   # ← HIT, done
    except Exception:
        pass
# Fallback cascade (original logic, preserved for resilience)
try: page.locator(".ant-modal-content:visible form") ...`}</pre>
                          </Space>
                        ),
                      },
                      {
                        key: '2',
                        label: 'Edit 2 — Executor (.py): load snapshot and substitute placeholder',
                        children: (
                          <Space direction="vertical" size="small">
                            <Text>Inside <Text code>build_oneforma_form_executor_sample_code(intent_json)</Text>:</Text>
                            <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`# P1: Inject semantic_snapshot for fast-path form location
if semantic_snapshot is None:
    try:
        _intent = json.loads(intent_json)
        _project = _intent.get("project", "oneforma")
        from ...config_loader import get_semantic_snapshot
        semantic_snapshot = get_semantic_snapshot(_project)
    except Exception:
        semantic_snapshot = {}

snapshot_json = json.dumps(semantic_snapshot or {}, ensure_ascii=False)
safe_snapshot = snapshot_json.replace("\\\\", "\\\\\\\\").replace("'", "\\\\'")
code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snapshot)`}</pre>
                          </Space>
                        ),
                      },
                    ]}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="OneForma status — all 4 executors wired (2026-07-03)"
                    description={(
                      <span>
                        form_executor.py · table_executor.py · page_executor.py · modal_executor.py —
                        all inject __SEMANTIC_SNAPSHOT_JSON__. Verification: build_oneforma_form_executor_sample_code(intent)
                        output contains <Text code>_semantic_snapshot = _json.loads({'{'}"form":{'{'}"container":".el-form"...{'}'}')</Text>,
                        no leftover <Text code>__SEMANTIC_SNAPSHOT_JSON__</Text> placeholder.
                      </span>
                    )}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="NEW in v3: Pre-sediment stage auto-runs after case import"
                    description={(
                      <span>
                        After cases are imported to DB, the <Text code>pre_sediment</Text> stage upserts
                        <Text code> CapabilityLearnedEntity</Text> rows with{' '}
                        <Text code>Source="harness_pre_sediment"</Text> and{' '}
                        <Text code>Confidence=0.7</Text> for every case step with{' '}
                        <Text code>intent_hint</Text>. This populates the FastPath cache <Text strong>before
                        the first run</Text> — FastPath HIT on first case execution means{' '}
                        <Text strong>0 LLM Router calls</Text>.
                      </span>
                    )}
                  />
                </Card>

                {/* Step 7 — Smoke run (was Step 6) */}
                <Card title={<span><PlayCircleOutlined style={{ color: '#13c2c2' }} /> Step 7 — Smoke Run & Ship (QA)</span>}>
                  <Paragraph type="secondary">
                    Restart MCP Server so new templates load, then trigger a Run from start on a simple case.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{`# 1. Restart MCP Server
Stop-Process -Id <PID> -Force
cd CN_Digital_AITesting_MCPPlaywrightCMP
python main.py

# 2. Verify ports listening
netstat -ano | findstr ":8002 :5001 :5173"

# 3. Trigger a Run from start (via frontend UI or CLI)
curl -X POST "http://localhost:5001/Cli/Run" \\
  -H "Content-Type: application/json" \\
  -d '{"ProjectId":<pid>,"EnvironmentId":<eid>,"TestCaseIds":"<tid>","TriggerType":"Manual"}'

# 4. Watch MCP logs for FAST-PATH mentions
#    Expected: each locator call ~1.5s (vs 9s before)`}</pre>
                  <Alert type="success" showIcon message="If a step fails, AutoHeal falls back to the cascade — case still completes. No regression risk." />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 4: Fast-Path Deep Dive ────────────────────────────
          {
            key: 'fastpath',
            label: (<span><ThunderboltOutlined /> 4. Fast-Path</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <BulbOutlined style={{ color: '#fa8c16' }} /> What is "Fast-Path"?
                  </Title>
                  <Paragraph>
                    <Text strong>Fast-path</Text> is a priority-1 selector lookup that runs <em>before</em> the
                    legacy cascade. Think of it as a <Text strong>VIP lane at airport security</Text>:
                  </Paragraph>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <div style={{ padding: 12, background: '#f6ffed', border: '1px solid #b7eb8f', borderRadius: 6 }}>
                      <Text strong style={{ color: '#389e0d' }}>VIP lane (Fast-Path):</Text> If your project has a
                      <Text code> semantic_snapshot </Text> YAML, the locator tries ONE selector (the one probe
                      verified works) and returns immediately. <Text strong>~1.5 seconds</Text>.
                    </div>
                    <div style={{ padding: 12, background: '#fff7e6', border: '1px solid #ffd591', borderRadius: 6 }}>
                      <Text strong style={{ color: '#fa8c16' }}>Regular lane (Fallback cascade):</Text> If the VIP
                      selector misses (rare, e.g. a modal popped up), it falls through to the original 6-layer
                      cascade which tries <Text code>.ant-modal form</Text> → <Text code>.ant-form</Text> →
                      <Text code> .el-form</Text> → page. <Text strong>~9 seconds</Text>.
                    </div>
                  </Space>
                  <Paragraph style={{ marginTop: 12 }} type="secondary">
                    <Text strong>Net effect: 9s → 1.5s per locator call (6x speedup), 100% backward compatible.</Text>
                  </Paragraph>
                </Card>

                <Card title={<span><ThunderboltOutlined /> Before vs After</span>}>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{FASTPATH_PRINCIPLE_DIAGRAM}</pre>
                </Card>

                <Card title={<span><CodeOutlined /> The Last Mile — 3 Aligned Components</span>}>
                  <Paragraph type="secondary">
                    "form_template connects to fast-path" means <Text strong>3 things aligned</Text>. If any one
                    is missing, fast-path silently skips (no failure, just slower):
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#389e0d' }}>{LAST_MILE_DIAGRAM}</pre>
                </Card>

                <Card title={<span><FileSearchOutlined /> oneforma.gen.yaml — The Snapshot File</span>}>
                  <Paragraph type="secondary">
                    Auto-generated by probe, <Text strong>do not edit</Text> (manual overrides go in
                    <Text code> oneforma.yaml</Text>; runtime deep-merges, manual wins).
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12 }}>{ONEFORMA_GEN_YAML}</pre>
                </Card>
              </Space>
            ),
          },

          // ─── Tab 5: OneForma Case Study ────────────────────────────
          {
            key: 'case',
            label: (<span><DatabaseOutlined /> 5. OneForma Case</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <DeploymentUnitOutlined style={{ color: '#722ed1' }} /> 17 Probed Pages — Capture Result
                  </Title>
                  <Paragraph type="secondary">
                    The probe crawled 17 pages across 5 OneForma modules. All returned framework=OneForma
                    (ElementUI + ofmain-* custom layer). 15 pages have a table, all 17 have a form.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={PROBED_PAGES}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      {
                        title: 'Module', dataIndex: 'module', key: 'module', width: 110,
                        render: (v: string) => <Tag color="purple">{v}</Tag>,
                      },
                      { title: 'Page', dataIndex: 'page', key: 'page' },
                      { title: 'URL Path', dataIndex: 'url', key: 'url', ellipsis: true,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      {
                        title: 'Table', dataIndex: 'hasTable', key: 'hasTable', align: 'center' as const, width: 70,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text>,
                      },
                      {
                        title: 'Form', dataIndex: 'hasForm', key: 'hasForm', align: 'center' as const, width: 70,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text>,
                      },
                      {
                        title: 'Status', dataIndex: 'status', key: 'status', width: 100,
                        render: () => <Tag color="success">captured</Tag>,
                      },
                    ]}
                  />
                </Card>

                <Alert
                  type="info"
                  showIcon
                  message="Are all 17 pages' definitions actually used?"
                  description={(
                    <span>
                      <Text strong>YES</Text> — but not in a per-page manner. The probe crawls each of the 17 pages
                      individually (per-page DOM detection), but the merge result (<Text code>oneforma.gen.yaml</Text>)
                      is a <Text strong>PROJECT-LEVEL single snapshot</Text> — one set of form/table/icon/menu/button
                      selectors. All 17 pages CONTRIBUTE to verifying the framework (ElementUI + ofmain-*) is consistent
                      across the project. Per-page differences (e.g. a page with a special form) are NOT preserved in
                      the current architecture. <Text strong>Future enhancement:</Text> per-page semantic_snapshot
                      keyed by PageUrl hash, so a special page can have its own form.container override.
                    </span>
                  )}
                />

                <Card title={<span><BugOutlined /> Why SuperAdmin? Why 17 Pages?</span>}>
                  <Paragraph>
                    OneForma has 5 modules with role-based access control:
                  </Paragraph>
                  <Space wrap size="small">
                    <Tag color="blue">PROJECT (2 pages)</Tag>
                    <Tag color="blue">RECRUITMENT (9 pages)</Tag>
                    <Tag color="blue">PAYMENTS (1 page)</Tag>
                    <Tag color="blue">ADMINISTRATION (4 pages)</Tag>
                    <Tag color="blue">TASKS (1 page)</Tag>
                  </Space>
                  <Paragraph style={{ marginTop: 12 }}>
                    A regular user account sees only a subset → probe would miss pages → snapshot incomplete.
                    <Text strong> test_superadmin@centific.com</Text> (SuperAdmin) sees all 17 pages → snapshot
                    covers the full app. The 17-page list was defined in
                    <Text code> scripts/probes/probe_oneforma_semantic.py</Text> based on OneForma's sitemap.
                  </Paragraph>
                </Card>

                <Card title={<span><ShareAltOutlined /> Probe → DB → YAML → Runtime Data Flow</span>}>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>{RUN_PRINCIPLE_DIAGRAM}</pre>
                </Card>

                {/* ─── Section A: Harness vs Execution Asymmetry ─── */}
                <Card title={<span><SwapOutlined /> Harness vs Execution Asymmetry / Harness 与执行的不对称性</span>}>
                  {/* Core insight quote — prominent callout */}
                  <div style={{
                    padding: '20px 24px',
                    marginBottom: 20,
                    background: 'linear-gradient(135deg, #fffbe6 0%, #fff7e6 100%)',
                    border: '2px solid #faad14',
                    borderRadius: 8,
                    boxShadow: '0 2px 8px rgba(250, 173, 20, 0.15)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
                      <BulbOutlined style={{ color: '#fa8c16', fontSize: 26, marginTop: 2 }} />
                      <div>
                        <Text strong style={{ color: '#ad6800', fontSize: 12, display: 'block', marginBottom: 6, letterSpacing: 1 }}>
                          核心洞察 · CORE INSIGHT
                        </Text>
                        <Text strong style={{ color: '#874d00', fontSize: 16, lineHeight: 1.7, display: 'block' }}>
                          核心洞察：Harness 的"全步骤可见性"是执行层没有的优势——静态预检是高杠杆投资。
                        </Text>
                        <Text style={{ color: '#a67c00', fontSize: 12, display: 'block', marginTop: 6 }}>
                          Harness's "all-step visibility" is an advantage the execution layer lacks — static pre-check is a high-leverage investment.
                        </Text>
                      </div>
                    </div>
                  </div>

                  {/* 6-dimension comparison table */}
                  <Paragraph style={{ marginBottom: 8 }}>
                    <Text strong style={{ color: '#096dd9' }}>
                      <EyeOutlined /> Harness vs Execution — 6-Dimension Comparison / 六维对比
                    </Text>
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={HARNESS_VS_EXECUTION_DIMENSIONS}
                    rowKey="key"
                    columns={[
                      { title: 'Dimension / 维度', dataIndex: 'dimension', key: 'dimension', width: 200,
                        render: (v: string) => <Text strong style={{ color: '#003a8c' }}>{v}</Text> },
                      { title: 'Harness Stage / Harness 阶段', dataIndex: 'harness', key: 'harness',
                        render: (v: string) => (
                          <span style={{ display: 'inline-block', padding: '4px 8px', background: '#f6ffed', border: '1px solid #b7eb8f', borderRadius: 4 }}>
                            <Text style={{ color: '#389e0d' }}>{v}</Text>
                          </span>
                        ) },
                      { title: 'Execution Stage / 执行阶段', dataIndex: 'execution', key: 'execution',
                        render: (v: string) => (
                          <span style={{ display: 'inline-block', padding: '4px 8px', background: '#fff1f0', border: '1px solid #ffa39e', borderRadius: 4 }}>
                            <Text style={{ color: '#cf1322' }}>{v}</Text>
                          </span>
                        ) },
                    ]}
                  />

                  {/* 6 failure pattern categories */}
                  <Paragraph style={{ marginTop: 20, marginBottom: 8 }}>
                    <Text strong style={{ color: '#722ed1' }}>
                      <BugOutlined /> Failure Pattern Categories / 失败模式分类 (6 类)
                    </Text>
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={FAILURE_PATTERN_CATEGORIES}
                    rowKey="key"
                    columns={[
                      { title: 'Category / 类别', dataIndex: 'category', key: 'category', width: 240,
                        render: (v: string) => <Text strong style={{ color: '#531dab' }}>{v}</Text> },
                      { title: 'Pattern / 模式', dataIndex: 'pattern', key: 'pattern' },
                      { title: 'Static Check Feasibility / 静态检查可行性', dataIndex: 'feasibility', key: 'feasibility', width: 260,
                        render: (v: string, r: any) => (
                          <Tag color={r.staticCheckable ? 'success' : 'warning'} style={{ fontWeight: 600 }}>
                            {r.staticCheckable ? '✓ Statically checkable' : '⚠ Runtime only'} · {v}
                          </Tag>
                        ) },
                    ]}
                  />

                  {/* Summary statement */}
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 16 }}
                    message="~70% of V9 failures are statically preventable"
                    description={(
                      <span>
                        <Text strong style={{ color: '#389e0d' }}>
                          Categories A, B, C, D are statically checkable and account for ~70% of V9 failures.
                        </Text>
                        <br />
                        <Text type="secondary">
                          类别 A、B、C、D 可静态检查，约占 V9 失败的 ~70%。这意味着绝大多数失败可在"零浏览器成本"下预防。
                        </Text>
                      </span>
                    )}
                  />
                </Card>

                {/* ─── Section B: AI Tool Debugging & Fix Logic ─── */}
                <Card title={<span><ToolOutlined /> AI Tool Debugging & Fix Logic / AI 工具调试与修复逻辑</span>}>
                  <Paragraph type="secondary">
                    Categorized fix cards grouped by failure category. Each card documents the problem
                    (<Text type="secondary">问题</Text>), root cause (<Text type="secondary">根因</Text>),
                    fix (<Text type="secondary">修复</Text>), and the static-check prevention
                    (<Text type="secondary">预防</Text>) that would have caught it earlier.
                  </Paragraph>

                  {FIX_CARDS_BY_CATEGORY.map((cat) => (
                    <div key={cat.key} style={{ marginBottom: 16, border: `1px solid ${cat.color}33`, borderRadius: 8, overflow: 'hidden' }}>
                      {/* Category header bar */}
                      <div style={{
                        padding: '10px 14px',
                        background: cat.bg,
                        borderBottom: `1px solid ${cat.color}33`,
                        display: 'flex',
                        alignItems: 'center',
                        gap: 10,
                        flexWrap: 'wrap',
                      }}>
                        <span style={{ fontSize: 18 }}>{cat.icon}</span>
                        <Text strong style={{ color: cat.color, fontSize: 15 }}>{cat.title}</Text>
                        <Tag style={{ color: '#fff', background: cat.color, borderColor: cat.color, fontWeight: 600 }}>{cat.range}</Tag>
                      </div>

                      {/* Collapsible fix cards */}
                      <div style={{ padding: '8px 8px' }}>
                        <Collapse
                          ghost
                          items={cat.cards.map((card) => ({
                            key: card.id,
                            label: (
                              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                                <Tag style={{ color: '#fff', background: cat.color, borderColor: cat.color, fontWeight: 700 }}>{card.id}</Tag>
                                <Text strong style={{ color: '#262626' }}>{card.problem}</Text>
                              </span>
                            ),
                            children: (
                              <div style={{ padding: '8px 12px', borderLeft: `3px solid ${cat.color}`, marginLeft: 8, background: '#fafafa', borderRadius: 4 }}>
                                <Paragraph style={{ marginBottom: 6 }}>
                                  <Text type="secondary" style={{ color: '#8c8c8c' }}>Root cause / 根因: </Text>
                                  <Text style={{ color: '#5c0011' }}>{card.rootCause}</Text>
                                </Paragraph>
                                <Paragraph style={{ marginBottom: 6 }}>
                                  <Text type="secondary" style={{ color: '#389e0d' }}>✓ Fix / 修复: </Text>
                                  <Text code style={{ color: '#135200', background: '#f6ffed' }}>{card.fix}</Text>
                                </Paragraph>
                                <Paragraph style={{ marginBottom: 0 }}>
                                  <Text type="secondary" style={{ color: '#722ed1' }}>🛡 Prevention / 预防: </Text>
                                  <Tag color="purple" style={{ fontWeight: 600 }}>{card.prevention}</Tag>
                                </Paragraph>
                              </div>
                            ),
                          }))}
                        />
                      </div>
                    </div>
                  ))}

                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 8 }}
                    message="Prevention legend / 预防图例"
                    description={(
                      <Space wrap size="small">
                        <Tag color="purple">Check A — Helper registration</Tag>
                        <Tag color="purple">Check B — Label/DNA consistency</Tag>
                        <Tag color="purple">Check C — Cross-step reachability</Tag>
                        <Tag color="purple">Check D — Field serialization</Tag>
                        <Tag color="orange">Check E — Strict-mode whitelist</Tag>
                        <Tag color="magenta">Check F — Toast/modal timing</Tag>
                      </Space>
                    )}
                  />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 6: Testing Coworker Case (Dogfooding) ────────────────
          {
            key: 'testing-coworker',
            label: (<span><ExperimentOutlined /> 6. Testing Coworker Case</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ExperimentOutlined style={{ color: '#13c2c2' }} /> Dogfooding — The Project Tests Itself
                  </Title>
                  <Paragraph>
                    <Text strong>Testing Coworker</Text> is this project's own dogfooding case study — the harness
                    uses itself to test its own web UI (<Text code>localhost:5173</Text>). Instead of manually
                    writing test cases, the harness pipeline <Text strong>auto-generates</Text> them from probe
                    results. This is the proof that <Text strong>"a new project gets ALL the experience
                    automatically"</Text> — just run one command and review the generated cases.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#13c2c2' }}>{TESTING_COWORKER_DIAGRAM}</pre>
                </Card>

                <Card title={<span><DeploymentUnitOutlined /> 7-Stage Harness Pipeline (3 Phases)</span>}>
                  <Paragraph>
                    The harness pipeline runs 7 stages across 3 phases end-to-end in <Text strong>~8 seconds</Text>, turning a
                    brand-new project into a fully-tested one with zero manual test case writing:
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', phase: 'Phase 1: Discovery', stage: 'source_probe', desc: 'static_probe + nav_menu_discoverer + element_registry build', output: '16 pages with runtime test_points' },
                      { key: '2', phase: 'Phase 1: Discovery', stage: 'runtime_census', desc: 'NEW — Playwright runtime DOM census (~3 min): runtime_visible / runtime_enabled', output: 'runtime_dom_inventory.json' },
                      { key: '3', phase: 'Phase 2: Understanding', stage: 'semantic_builder', desc: 'intent_extractor + ast_rules + semantic_model → semantic layer', output: 'intent hints + registries' },
                      { key: '4', phase: 'Phase 2: Understanding', stage: 'semantic_finalize', desc: 'Inline quality gate: snapshot + template + BLOCKING validation', output: 'semantic layer locked' },
                      { key: '5', phase: 'Phase 3: Generation', stage: 'case_generator', desc: 'Scenario-first cases + DNA handshake INLINE + search_discoverer INLINE', output: '524 cases (2026-08-06 snapshot)' },
                      { key: '6', phase: 'Phase 3: Generation', stage: 'validation', desc: 'dry_run + convergence_audit + pass-rate quality gate', output: '19 passed, 5 in fix_loop' },
                      { key: '7', phase: 'Phase 3: Generation', stage: 'import_postprocess', desc: 'case_importer + executor_extender + pre_sediment', output: 'Cases ready to run' },
                    ]}
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Phase', dataIndex: 'phase', key: 'phase', width: 160,
                        render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'Stage', dataIndex: 'stage', key: 'stage',
                        render: (v: string) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
                      { title: 'What it does', dataIndex: 'desc', key: 'desc' },
                      { title: 'Output (Testing Coworker)', dataIndex: 'output', key: 'output',
                        render: (v: string) => <Tag color="cyan">{v}</Tag> },
                    ]}
                  />
                </Card>

                <Alert
                  type="success"
                  showIcon
                  message="One command to onboard a new project with ALL the experience"
                  description={(
                    <span>
                      A new project only needs to run the harness pipeline once. It analyzes ontology, probes
                      pages, extracts intents, finalizes semantic layer, generates scenario-routed cases
                      (including cross-object), performs DNA handshake, audits, and imports to the DB.
                      No manual test case writing needed. Just review the generated cases and run.
                      <br /><br />
                      <Text code>python -m semantic_harness._90_pipeline.run_pipeline --project &lt;project_name&gt;</Text>
                    </span>
                  )}
                />

                <Card title={<span><RocketOutlined /> Why Dogfooding Matters</span>}>
                  <Paragraph>
                    Testing Coworker proves the pipeline works on <Text strong>real, complex UIs</Text> —
                    the very UI you're reading right now. If the harness can test its own 16-page admin
                    console (with 67 search boxes, tables, forms, and modals), it can test yours too.
                    Every bug found in self-testing directly improves the pipeline for all other projects.
                  </Paragraph>
                  <Space wrap size="small">
                    <Tag color="cyan">16 pages with test_points</Tag>
                    <Tag color="cyan">67 search boxes</Tag>
                    <Tag color="green">524 cases generated</Tag>
                    <Tag color="green">19 passed audit</Tag>
                    <Tag color="orange">5 in fix_loop</Tag>
                    <Tag color="purple">~8 seconds total</Tag>
                  </Space>
                </Card>
              </Space>
            ),
          },

          // ─── Tab 7: Recording 语义学习闭环 (v2 新增) ───────────────
          {
            key: 'recording',
            label: (<span><VideoCameraOutlined /> 7. Recording 学习闭环</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>

                {/* 7.1 概念：教练带一遍 */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <TrophyOutlined style={{ color: '#eb2f96' }} /> 录制 = 教练带一遍（Live Learning）
                  </Title>
                  <Paragraph>
                    现有学习机制（AutoHealer / EAD / CapabilityGap）都是<strong>从失败学</strong>——
                    失败是偶发的，学习机会少。<Text strong>录制的新角色是"从成功学"</Text>——
                    用户 pause 后手动操作一遍给系统看，系统学到的不仅是"点了什么"，
                    还有"怎么点成功的"。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#eb2f96' }}>{RECORDING_CONCEPT_DIAGRAM}</pre>

                  <Paragraph style={{ marginTop: 12 }}>
                    <Text strong>学习机制对比：</Text>
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', mechanism: 'AutoHealer', learns: 'CSS 选择器', trigger: 'icon 定位失败', gap: '只从失败学，不覆盖 form/menu' },
                      { key: '2', mechanism: 'EAD', learns: '标签别名', trigger: 'label 不匹配', gap: '只学 label，不学 IntentHint' },
                      { key: '3', mechanism: 'CapabilityGap', learns: '缺口记录', trigger: 'LLM 路由无 builder', gap: '只记录缺口，不记录解决方案' },
                      { key: '4', mechanism: '★ Recording (NEW)', learns: 'IntentHint + selector + action_pattern', trigger: '用户录制（成功操作）', gap: '无 — 从成功学，常态学习' },
                    ]}
                    columns={[
                      { title: '机制', dataIndex: 'mechanism', key: 'mechanism',
                        render: (v: string) => v.startsWith('★') ? <Tag color="magenta">{v}</Tag> : <Text>{v}</Text> },
                      { title: '学习什么', dataIndex: 'learns', key: 'learns' },
                      { title: '触发条件', dataIndex: 'trigger', key: 'trigger' },
                      { title: '问题/局限', dataIndex: 'gap', key: 'gap' },
                    ]}
                  />
                </Card>

                {/* 7.2 3 通道反哺架构 */}
                <Card title={<span><ShareAltOutlined style={{ color: '#1677ff' }} /> 3 通道反哺架构（喂给 ActionCodegen，不绕过）</span>}>
                  <Paragraph type="secondary">
                    录制不产出"裸脚本"绕过 ActionCodegen，而是通过 <Text strong>3 个通道反哺</Text>
                    现有 executor + template + project.yaml 体系。保持执行链路一致性
                    （HEADER + helpers + probe 不丢）。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>{RECORDING_3CHANNELS_DIAGRAM}</pre>

                  <Paragraph style={{ marginTop: 12 }}>
                    <Text strong>产出 4 层，逐层递进：</Text>
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', output: 'NL 步骤', value: '可读、可理解', layer: '已有', channel: '—' },
                      { key: '2', output: 'IntentHint', value: '跳过 LLM 推断，极速路由', layer: '新增', channel: '通道1 → SemanticCache' },
                      { key: '3', output: 'selector_hint', value: '热更新 semantic_snapshot，增强 fast-path', layer: '新增', channel: '通道2 → recording.gen.yaml' },
                      { key: '4', output: 'action_pattern', value: '注册新 builder，解决 CapabilityGap', layer: '新增', channel: '通道3 → RecordingBasedBuilder' },
                    ]}
                    columns={[
                      { title: '产出', dataIndex: 'output', key: 'output',
                        render: (v: string, r: any) => r.layer === '新增' ? <Tag color="green">{v}</Tag> : <Text>{v}</Text> },
                      { title: '价值', dataIndex: 'value', key: 'value' },
                      { title: '层级', dataIndex: 'layer', key: 'layer', align: 'center' as const,
                        render: (v: string) => v === '新增' ? <Tag color="green">新增</Tag> : <Tag>已有</Tag> },
                      { title: '反哺通道', dataIndex: 'channel', key: 'channel' },
                    ]}
                  />
                </Card>

                {/* 7.3 冷热打通 */}
                <Card title={<span><FireOutlined style={{ color: '#fa541c' }} /> 冷热打通：probe（冷启动）vs 录制（热更新）</span>}>
                  <Paragraph type="secondary">
                    新项目接入时，probe 爬取 DOM 是"冷启动"（静态、一次性、实时性差）。
                    录制是"热更新"（live、ground truth、永远是最新成功操作）。
                    两者通过 <Text code>config_loader</Text> 三层 deep-merge 打通。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#fa541c' }}>{RECORDING_COLD_HOT_DIAGRAM}</pre>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="config_loader 三层 deep-merge 优先级"
                    description={(
                      <span>
                        <Text code>recording.gen.yaml</Text>（录制，最高）{' > '}
                        <Text code>{'{project}.yaml'}</Text>（手动维护，中）{' > '}
                        <Text code>{'{project}.gen.yaml'}</Text>（probe 产出，最低）。
                        录制是 ground truth，优先级最高。无 recording.gen.yaml 时 fallback 到 probe。
                      </span>
                    )}
                  />
                </Card>

                {/* 7.4 recording.gen.yaml 示例 */}
                <Card title={<span><CodeOutlined /> recording.gen.yaml — 录制产出的 YAML 示例</span>}>
                  <Paragraph type="secondary">
                    自动生成，由录制产出，<Text strong>do not edit</Text>。包含
                    <Text code> semantic_snapshot</Text>（selector 反哺）+
                    <Text code> behavior_params</Text>（行为参数反哺，v2.1 新增）+
                    <Text code> _audit_trail</Text>（冷热一致性检查记录）。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5 }}>{RECORDING_GEN_YAML_SAMPLE}</pre>
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="behavior_params 是 v2.1 新增的 behavior-level 反哺"
                    description={(
                      <span>
                        不只反哺 selector data，还反哺 executor 的<strong>行为参数</strong>：
                        <Text code> observed_timeouts</Text>（录制观察到的实际耗时，替代硬编码 10000ms）+
                        <Text code> popup_dismiss_selectors</Text>（用户手动关闭的 popup，补充 probe 漏检）+
                        <Text code> input_priority_hits</Text>（_locate_input 哪层 priority 最常命中，用于建议 template 重构）。
                        这是"打磨 executor + templates"的更深维度。
                      </span>
                    )}
                  />
                </Card>

                {/* 7.5 教练模式工作流 */}
                <Card title={<span><TrophyOutlined style={{ color: '#52c41a' }} /> 教练模式工作流（失败触发的录制）</span>}>
                  <Paragraph type="secondary">
                    Case 执行中某步骤失败时，用户可以 pause 后手动录制一遍正确操作（教练带一遍）。
                    系统学习后，下次重跑该 case 会自动用录制学到的 IntentHint + selector + builder。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#389e0d' }}>{RECORDING_COACH_FLOW_DIAGRAM}</pre>
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="教练一次，复用 10+ 次"
                    description={(
                      <span>
                        用户录制一次正确操作，系统通过 3 通道学习：
                        ① IntentHint 存入 SemanticCache（跳过 LLM）；
                        ② selector 存入 recording.gen.yaml（fast-path 命中）；
                        ③ action_pattern 注册新 builder（解决 CapabilityGap）。
                        下次重跑该 case，3 通道协同加速，LLM 调用从 2 次/step 降至 0 次/step。
                      </span>
                    )}
                  />
                </Card>

                {/* 7.6 成功指标 */}
                <Card title={<span><ExperimentOutlined style={{ color: '#722ed1' }} /> Success Metrics（目标）</span>}>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', metric: 'Case 重跑 LLM 调用次数', before: '2 次/step（intent + script）', after: '0 次/step（缓存命中时）' },
                      { key: '2', metric: 'fast-path 命中率', before: '60%（probe selector 可能过时）', after: '90%+（录制 selector 是 ground truth）' },
                      { key: '3', metric: 'fast-path 定位耗时', before: '1.5s（probe selector）', after: '0.5s（录制 selector 更精准）' },
                      { key: '4', metric: 'CapabilityGap 解决率', before: '手动补全', after: '录制自动注册 builder 解决 30%+' },
                      { key: '5', metric: '自愈成功率', before: '30-50%', after: '60-80%（HealRouter 用 LearnedSelector）' },
                      { key: '6', metric: '教练一次，复用次数', before: 'N/A', after: '> 10 次/录制（同项目内）' },
                      { key: '7', metric: '新项目冷启动后首次 run 失败率', before: '30%+（probe 漏检）', after: '< 10%（录制补齐漏检 selector）' },
                      { key: '8', metric: 'probe selector 过时检测周期', before: '永远不知道（直到 case 失败）', after: '每次录制即校验（冷热一致性检查）' },
                      { key: '9', metric: 'template 行为参数准确度', before: '硬编码经验值（如 timeout=10000）', after: '录制观察值（如实际耗时 8000ms）' },
                    ]}
                    columns={[
                      { title: '指标', dataIndex: 'metric', key: 'metric' },
                      { title: '现状', dataIndex: 'before', key: 'before',
                        render: (v: string) => <Text type="secondary">{v}</Text> },
                      { title: '目标', dataIndex: 'after', key: 'after',
                        render: (v: string) => <Text strong style={{ color: '#52c41a' }}>{v}</Text> },
                    ]}
                  />
                </Card>

              </Space>
            ),
          },

          // ─── Tab 8: FAQ ────────────────────────────────────────────
          {
            key: 'faq',
            label: (<span><BulbOutlined /> 8. FAQ</span>),
            children: (
              <Card>
                <Collapse
                  items={FAQ_ITEMS.map((item, idx) => ({
                    key: String(idx),
                    label: <Text strong>{item.q}</Text>,
                    children: <Paragraph style={{ marginBottom: 0 }}>{item.a}</Paragraph>,
                  }))}
                />
              </Card>
            ),
          },
          // ─── Tab 9: IntentHint Flow Analysis ───────────────────
          {
            key: 'intenthint-flow',
            label: (<span><BugOutlined /> 9. IntentHint Flow</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Hero */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <BugOutlined style={{ color: '#fa541c' }} /> IntentHint & RunHistory.TestStepComplete Flow Analysis
                  </Title>
                  <Paragraph>
                    This section traces the complete data flow of <Text strong>IntentHint</Text> and{' '}
                    <Text strong>RunHistory.TestStepComplete</Text> across all three run modes
                    (Run Standard / Run From Start / Run Lock). It answers the critical question:
                    <Text strong> why does IntentHint become empty at execution time, and how was it fixed?</Text>
                  </Paragraph>
                  <Alert
                    type="success"
                    showIcon
                    message="Root Cause Fixed"
                    description="OrchestratorEngine.cs L256 was overwriting standardized JSON (with intent_hint) with raw TestCase.TestStepComplete (without intent_hint). Fix: only sync TestStepComplete when runMode != 'standard'."
                    style={{ marginBottom: 16 }}
                  />
                </Card>

                {/* Q1: What is IntentHint? */}
                <Card title={<span><BulbOutlined /> Q1 — What is IntentHint and Who Consumes It?</span>}>
                  <Paragraph>
                    <Text strong>IntentHint</Text> is a structured intent hint generated by LLM during standardization.
                    It contains <Text code>{`{context, action, target_type, label, value, column, row, wait_navigation, expected}`}</Text>.
                    Downstream consumers all rely on <Text code>step.ParsedIntentHint</Text>:
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { consumer: 'EAD (ElementAliasDictionary)', reads: 'ParsedIntentHint.Label', risk: 'skip (empty alias)' },
                      { consumer: 'HealRouter', reads: 'ParsedIntentHint', risk: 'fallback routing (less efficient)' },
                      { consumer: 'HealSignal', reads: 'ParsedIntentHint', risk: 'fallback classification' },
                      { consumer: 'CapabilityGap reporting', reads: 'ParsedIntentHint', risk: 'InferGapFromStep fallback (unknown bucket)' },
                      { consumer: 'CapabilityLearned upsert', reads: 'ParsedIntentHint', risk: 'cannot sediment verified intent' },
                      { consumer: 'VerifyIntentBuilder', reads: 'ParsedIntentHint', risk: 'LLM script generation (slower)' },
                      { consumer: 'RouteViaLlmAsync', reads: 'ParsedIntentHint', risk: 'LLM routing without hint (less accurate)' },
                      { consumer: 'Recording NL conversion', reads: 'ParsedIntentHint', risk: 'missing context' },
                    ]}
                    columns={[
                      { title: 'Consumer', dataIndex: 'consumer', key: 'consumer' },
                      { title: 'Reads', dataIndex: 'reads', key: 'reads' },
                      { title: 'When Empty', dataIndex: 'risk', key: 'risk' },
                    ]}
                  />
                </Card>

                {/* Q2: Complete Flow Diagram */}
                <Card title={<span><NodeIndexOutlined /> Q2 — Complete Data Flow Diagram (3 Run Modes)</span>}>
                  <Paragraph>
                    The diagram below shows how <Text strong>TestStepComplete</Text> flows from TestCase to RunHistory
                    to OrchestratorStepExecutor, and where IntentHint is generated, lost, and restored.
                  </Paragraph>
                  <pre className={styles.diagram}>{`┌─────────────────────────────────────────────────────────────────────────┐
│                    TestCase.TestStepComplete (DB)                       │
│                    = User-edited raw NL steps                           │
│                    = NO intent_hint                                    │
└────────────────────────────────┬────────────────────────────────────────┘
                                 │
                  ┌──────────────┼──────────────┐
                  ▼              ▼              ▼
           Run Standard     Run From Start    Run Lock
                  │              │              │
                  ▼              ▼              ▼
        ┌─────────────────┐ ┌──────────┐ ┌──────────┐
        │ TestCaseCtrl    │ │TestCase  │ │TestCase  │
        │ CreateStandardRun│ │CreateStart│ │CreateLock│
        └────────┬────────┘ └────┬─────┘ └────┬─────┘
                 │               │            │
                 ▼               ▼            ▼
        ┌────────────────┐  ┌─────────┐  ┌─────────┐
        │ LLM Standardize│  │(no std) │  │(no std) │
        │ gen intent_hint│  │raw NL   │  │raw NL   │
        └────────┬───────┘  └────┬────┘  └────┬────┘
                 │               │            │
                 ▼               ▼            ▼
        ┌──────────────────────────────────────────────┐
        │    EnqueueService.EnqueueTestCaseAsync        │
        │  ┌──────────────────────────────────────────┐ │
        │  │ ResolveTestStepCompleteEncoded(request)  │ │
        │  │   Standard → standardized JSON (w/ hint) │ │
        │  │   Start    → raw NL                      │ │
        │  │   Lock     → raw NL                      │ │
        │  └────────────────┬─────────────────────────┘ │
        │                   ▼                           │
        │  RunHistoryFactory.CreateFromTestCaseEntity   │
        │    → RunHistory.TestStepComplete = encoded     │
        │  SaveForm(runHistory) → DB                    │
        └──────────────────────┬───────────────────────┘
                               │
                               ▼
        ┌──────────────────────────────────────────────┐
        │       ExecuteAsync (existingRunHistoryId)      │
        │                                              │
        │  1. Load TestCase (tc)                       │
        │  2. Load existing RunHistory                  │
        │  3. Reuse branch (L260-267):                 │
        │     ┌────────────────────────────────────────┐│
        │     │ [BEFORE FIX] L256:                     ││
        │     │   runHistory.TestStepComplete = tc.TSC ││
        │     │   → Standard: OVERWRITES std JSON     ││
        │     │     → LOSES intent_hint!               ││
        │     │   → Start: syncs raw NL (OK, L452 std) ││
        │     │   → Lock: syncs raw NL (OK, uses lock) ││
        │     ├────────────────────────────────────────┤│
        │     │ [AFTER FIX] if (runMode != "standard")││
        │     │   runHistory.TestStepComplete = tc.TSC││
        │     │   → Standard: SKIP sync → KEEPS hint  ││
        │     │   → Start: sync raw NL → L452 std OK  ││
        │     │   → Lock: sync raw NL → uses lock OK  ││
        │     └────────────────────────────────────────┘│
        │  4. SaveForm(runHistory)                     │
        └──────────────────────┬───────────────────────┘
                               │
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
       Run Standard       Run From Start     Run Lock
              │                │                │
              │                ▼                │
              │   ┌──────────────────────┐     │
              │   │ StandardizeViaOpenAi │     │
              │   │ gen standardized JSON│     │
              │   │ (with intent_hint)  │     │
              │   └──────────┬───────────┘     │
              │              ▼                 │
              │   L452: runHistory.TSC =       │
              │   standardizeResult.StdSteps   │
              │              │                 │
              │              ▼                 │
              │   (std JSON written)           │
              │                                │
              ▼              ▼                 ▼
        ┌──────────────────────────────────────────────┐
        │         OrchestratorStepExecutor               │
        │                                              │
        │  Run Standard: IntentHint OK (from Enqueue)  │
        │  Run Start:    IntentHint OK (from L452)     │
        │  Run Lock:     uses lockedScript (no hint)   │
        │                                              │
        │  → EAD hard-override (needs Label)           │
        │  → HealRouter (needs IntentHint)             │
        │  → CapabilityLearned upsert                 │
        │  → VerifyIntentBuilder                       │
        └──────────────────────────────────────────────┘`}</pre>
                </Card>

                {/* Q3: Why was TestStepComplete synced? */}
                <Card title={<span><BugOutlined /> Q3 — Why Was TestStepComplete Synced at L256?</span>}>
                  <Paragraph>
                    The original sync <Text code>runHistory.TestStepComplete = tc.TestStepComplete</Text> was added
                    to fix a <Text strong>Run From Start</Text> issue: when users edited TestCase steps, RunHistory
                    kept stale steps, causing "I edited but it still runs old steps" behavior.
                  </Paragraph>
                  <Alert
                    type="info"
                    showIcon
                    message="The sync itself is correct for Run From Start and Run Lock — but harmful for Run Standard."
                    description="Run Standard already has standardized JSON (with intent_hint) written by EnqueueService. Overwriting it with raw TestCase.TestStepComplete (without intent_hint) destroys the LLM-generated intent hints."
                    style={{ marginBottom: 16 }}
                  />
                  <Paragraph>
                    <Text strong>Fix:</Text> Wrap the sync in <Text code>{`if (runMode != "standard")`}</Text>.
                    This preserves the original fix for Run From Start / Run Lock while protecting Run Standard's intent_hint.
                  </Paragraph>
                </Card>

                {/* Q4: Step number + intent_hint concerns */}
                <Card title={<span><ExclamationCircleOutlined /> Q4 — Step Deletion/Addition & IntentHint Concerns</span>}>
                  <Paragraph>
                    <Text strong>Concern:</Text> "If I delete two steps and add a new one, step_no may be scrambled
                    and intent_hint would be completely wrong."
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      {
                        mode: 'Run Standard',
                        behavior: 'LLM re-standardizes every time',
                        stepNo: 'Re-numbered (1-based)',
                        intentHint: 'Freshly generated',
                        risk: 'None',
                      },
                      {
                        mode: 'Run From Start',
                        behavior: 'L256 syncs latest NL → L452 standardizes',
                        stepNo: 'Re-numbered by LLM',
                        intentHint: 'Freshly generated at L452',
                        risk: 'None',
                      },
                      {
                        mode: 'Run Lock',
                        behavior: 'Uses locked scripts from DB',
                        stepNo: 'From locked scripts',
                        intentHint: 'Not consumed (uses script)',
                        risk: 'Stale lock may mismatch edited steps — cascade unlock handles this',
                      },
                    ]}
                    columns={[
                      { title: 'Run Mode', dataIndex: 'mode', key: 'mode' },
                      { title: 'Behavior', dataIndex: 'behavior', key: 'behavior' },
                      { title: 'Step No', dataIndex: 'stepNo', key: 'stepNo' },
                      { title: 'IntentHint', dataIndex: 'intentHint', key: 'intentHint' },
                      { title: 'Risk', dataIndex: 'risk', key: 'risk' },
                    ]}
                  />
                  <Paragraph style={{ marginTop: 12 }}>
                    <Text strong>Conclusion:</Text> Run Standard and Run From Start re-generate intent_hint every run,
                    so step edits are always reflected. Run Lock uses locked scripts — when steps are modified,
                    <Text code> SyncVariablesFromSteps</Text> + <Text code>CreateOrUpdateTestcase</Text> trigger
                    cascade unlock to invalidate stale locks.
                  </Paragraph>
                </Card>

                {/* Q5: Impact summary */}
                <Card title={<span><CheckCircleTwoTone twoToneColor="#52c41a" /> Q5 — Fix Impact Summary</span>}>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { mode: 'Run Standard', before: 'IntentHint LOST (EAD skip, HealRouter fallback)', after: 'IntentHint OK (EAD works, HealRouter works)' },
                      { mode: 'Run From Start', before: 'OK (L452 re-standardizes)', after: 'OK (unchanged)' },
                      { mode: 'Run Lock', before: 'OK (uses lockedScript)', after: 'OK (unchanged)' },
                    ]}
                    columns={[
                      { title: 'Run Mode', dataIndex: 'mode', key: 'mode' },
                      { title: 'Before Fix', dataIndex: 'before', key: 'before' },
                      { title: 'After Fix', dataIndex: 'after', key: 'after' },
                    ]}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 16 }}
                    message="All 8 downstream consumers (EAD, HealRouter, HealSignal, CapabilityGap, CapabilityLearned, VerifyIntentBuilder, RouteViaLlmAsync, Recording) automatically recover after the fix."
                  />
                </Card>

                {/* Code Reference */}
                <Card title={<span><CodeOutlined /> Fix Location</span>}>
                  <pre className={styles.diagram}>{`// OrchestratorEngine.cs L260-267 (after fix)

runHistory.TestCaseDetail = tc.TestCaseDetail;
runHistory.ExpectedResult = tc.ExpectedResult;
runHistory.Preconditions = tc.Preconditions;
if (runMode != "standard")
{
    // Run From Start / Run Lock: sync raw NL (will be re-standardized at L452)
    runHistory.TestStepComplete = tc.TestStepComplete;
    runHistory.TestStepCompleteParameter = tc.TestStepCompleteParameter;
}
// Run Standard: SKIP sync — EnqueueService already wrote standardized JSON
//   with intent_hint. Syncing raw TestCase.TestStepComplete would LOSE intent_hint.`}</pre>
                </Card>
              </Space>
            ),
          },

          // ─── Tab 10: Chained Locator (NEW) ─────────────────────────
          {
            key: 'chained-locator',
            label: (<span><ShareAltOutlined /> 10. Chained Locator</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Hero */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ShareAltOutlined style={{ color: '#1677ff' }} /> Chained Locator — Cross-Project Common Layer
                  </Title>
                  <Paragraph>
                    <Text strong>Chained Locator</Text> is Playwright's pattern for locating
                    no-label controls (shadcn Switch, icon-only buttons, table cells) by chaining
                    a container locator with an inner element locator. This platform standardized
                    the pattern into <Text strong>6 action scenarios + 1 verify scenario</Text>,
                    all supported cross-project via a shared layer.
                  </Paragraph>
                  <Alert
                    type="success"
                    showIcon
                    message="Cross-project: zero-config for new projects"
                    description={(
                      <span>
                        All 4 existing projects (centrifuge_pricing / oneforma / flow / ups) are already wired
                        via <Text code>ExecutorBase.build()</Text>. <strong>New projects inherit support
                        automatically</strong> by subclassing <Text code>ExecutorBase</Text> — the
                        <Text code> shared_ui_helpers.py.tpl</Text> file is prepended to every
                        <Text code> sample_code</Text> with no per-project loader code required.
                      </span>
                    )}
                  />
                </Card>

                {/* Architecture */}
                <Card title={<span><NodeIndexOutlined /> Architecture — Where the common layer lives</span>}>
                  <Paragraph type="secondary">
                    The shared layer sits between the project-specific executor and the project-specific
                    template. All 7 scenarios are implemented once, consumed by all projects.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>{CHAINED_LOCATOR_ARCH_DIAGRAM}</pre>
                </Card>

                {/* 7 scenarios table */}
                <Card title={<span><AimOutlined /> The 7 Scenarios (6 actions + 1 verify)</span>}>
                  <Paragraph type="secondary">
                    Each scenario has a fixed NL convention syntax:{' '}
                    <Text code>{`<Action> <control> in [heading] <container_type>`}</Text>.
                    The <Text code>[]</Text> marker contains the container heading (h3-h6 or legend)
                    used to scope the chained locator.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={CHAINED_LOCATOR_SCENARIOS}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Scenario', dataIndex: 'scenario', key: 'scenario' },
                      { title: 'NL Convention', dataIndex: 'convention', key: 'convention',
                        render: (v: string) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
                      { title: 'Supported Projects', dataIndex: 'projects', key: 'projects',
                        render: (v: string) => <Tag color="blue">{v}</Tag> },
                      {
                        title: 'Auto', dataIndex: 'autoSupported', key: 'autoSupported',
                        align: 'center' as const, width: 60,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text>,
                      },
                    ]}
                  />
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Full examples with DOM + NL syntax + locator output -> see Tips page"
                    description={(
                      <span>
                        The <Text strong>Tips</Text> page (sidebar Docs menu, then Tips) has detailed
                        examples for each scenario: a concrete DOM sample, the NL step, the generated
                        Playwright chained locator, the intent_hint JSON the LLM emits, plus a live
                        table preview for the row and column scenarios.
                      </span>
                    )}
                  />
                </Card>

                {/* NL syntax decision tree */}
                <Card title={<span><BulbOutlined /> How to Write a Chained Locator NL Step</span>}>
                  <Paragraph type="secondary">
                    Decision tree: when to use Chained Locator convention vs. normal NL syntax.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#722ed1' }}>{NL_STEP_DECISION_DIAGRAM}</pre>
                </Card>

                {/* New project onboarding */}
                <Card title={<span><RocketOutlined /> New Project Onboarding Checklist</span>}>
                  <Paragraph type="secondary">
                    How a brand-new project gets Chained Locator support. Steps 1-5 are dev setup
                    (one-time per project). Steps 6-8 are ongoing (per test case).
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={NEW_PROJECT_CHECKLIST}
                    rowKey="step"
                    columns={[
                      { title: 'Step', dataIndex: 'step', key: 'step', width: 50 },
                      { title: 'Action', dataIndex: 'action', key: 'action' },
                      { title: 'Who', dataIndex: 'who', key: 'who', width: 80,
                        render: (v: string) => (
                          <Tag color={v === 'Dev' ? 'green' : v === 'BA' ? 'blue' : v === 'QA' ? 'orange' : 'purple'}>{v}</Tag>
                        ) },
                      { title: 'Auto', dataIndex: 'auto', key: 'auto', align: 'center' as const, width: 60,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text> },
                    ]}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="How to wire shared_ui_helpers for a NEW project"
                    description={(
                      <div>
                        <Paragraph style={{ marginTop: 8, marginBottom: 8 }}>
                          <Text strong>Step 1:</Text> Create{' '}
                          <Text code>projects/{`{project}`}/{`{context}`}_executor.py</Text> that
                          subclasses <Text code>ExecutorBase</Text>:
                        </Paragraph>
                        <pre className={styles.codeBlock} style={{ fontSize: 11, margin: '0 0 8px 0' }}>{`from src.mcp_server.template_base import ExecutorBase

class FooPageExecutor(ExecutorBase):
    CONTEXT = "foo_page"
    SAMPLE_TEMPLATE = _FOO_SAMPLE_TEMPLATE   # full template string
    HELPER_NAMES = [...]                      # project-specific helpers
    ACTION_BLOCKS = {...}                     # action -> normalized action block
    ACTION_HELPERS = {...}                    # action -> list of helper names needed
    FALLBACK_BLOCK = "..."

FooPageExecutor.register()`}</pre>
                        <Paragraph style={{ marginBottom: 4 }}>
                          <Text strong>Step 2:</Text> That's it. <Text code>ExecutorBase.build()</Text>{' '}
                          automatically prepends <Text code>shared_ui_helpers.py.tpl</Text> to every
                          generated <Text code>sample_code</Text>. Project ACTION_BLOCKs can call shared
                          helpers (<Text code>_locate_button_in_row</Text>,{' '}
                          <Text code>_locate_icon_button</Text>, etc.) directly — no import, no loader.
                        </Paragraph>
                        <Paragraph style={{ marginBottom: 0, color: '#888' }}>
                          <Text strong>Step 3 (optional override):</Text> Define the same{' '}
                          <Text code>async def _xxx(...)</Text> in your project template to shadow the
                          shared version (project's definition appears later in spliced code → wins).
                        </Paragraph>
                        <Paragraph style={{ marginTop: 8, marginBottom: 0, color: '#888' }}>
                          <Text strong>Adding a new shared helper</Text> (not project-specific): define{' '}
                          <Text code>async def _xxx(...)</Text> in{' '}
                          <Text code>shared_ui_helpers.py.tpl</Text>. It's auto-discovered by{' '}
                          <Text code>__init_subclass__</Text> via AST parsing and compile-checked at
                          MCP startup — no manual registration.
                        </Paragraph>
                      </div>
                    )}
                  />
                </Card>

                {/* Existing projects status */}
                <Card title={<span><CheckCircleTwoTone twoToneColor="#52c41a" /> Existing Projects — Already Supported</span>}>
                  <Paragraph type="secondary">
                    All projects subclassing <Text code>ExecutorBase</Text> get shared helpers auto-prepended
                    by <Text code>build()</Text>. Each row below shows the project's executor wiring status.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: 'centrifuge_pricing', project: 'centrifuge_pricing', formExecutor: true, pageExecutor: true, tableExecutor: true, modalExecutor: true, lastUpdated: '2026-07-17' },
                      { key: 'oneforma', project: 'oneforma', formExecutor: true, pageExecutor: true, tableExecutor: true, modalExecutor: true, lastUpdated: '2026-07-14' },
                      { key: 'flow', project: 'flow', formExecutor: true, pageExecutor: true, tableExecutor: true, modalExecutor: true, lastUpdated: '2026-07-14' },
                      { key: 'ups', project: 'ups', formExecutor: true, pageExecutor: true, tableExecutor: true, modalExecutor: true, lastUpdated: '2026-07-14' },
                      { key: 'intune', project: 'intune', formExecutor: true, pageExecutor: true, tableExecutor: false, modalExecutor: true, lastUpdated: '2026-07-15' },
                    ]}
                    columns={[
                      { title: 'Project', dataIndex: 'project', key: 'project',
                        render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'form_executor', dataIndex: 'formExecutor', key: 'formExecutor', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text> },
                      { title: 'page_executor', dataIndex: 'pageExecutor', key: 'pageExecutor', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text> },
                      { title: 'table_executor', dataIndex: 'tableExecutor', key: 'tableExecutor', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="warning">legacy</Text> },
                      { title: 'modal_executor', dataIndex: 'modalExecutor', key: 'modalExecutor', align: 'center' as const,
                        render: (v: boolean) => v ? <CheckCircleTwoTone twoToneColor="#52c41a" /> : <Text type="secondary">—</Text> },
                      { title: 'Last Updated', dataIndex: 'lastUpdated', key: 'lastUpdated' },
                    ]}
                  />
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="intune/table_executor is the only legacy executor not yet on ExecutorBase"
                    description={(
                      <span>
                        It uses Fluent UI <Text code>ms-DetailsList</Text> (Azure Portal), whose DOM structure
                        differs from shadcn tables — the shared row-match selectors
                        (<Text code>table tbody tr</Text>) do not apply. A dedicated intune row-match helper
                        is a future enhancement, not blocking current case runs.
                      </span>
                    )}
                  />
                </Card>

                {/* V7 Closure + V8 Roadmap callout */}
                <Card title={<span><SafetyCertificateOutlined style={{ color: '#52c41a' }} /> V7 Closure + V8 Dedup Roadmap</span>}>
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message="V7 (closed-loop delete) shipped 2026-07-14"
                    description={
                      <Paragraph style={{ margin: 0, whiteSpace: 'pre-wrap', fontFamily: 'monospace', fontSize: 12 }}>
                        {V8_V7_CLOSURE_CALLOUT}
                      </Paragraph>
                    }
                  />
                  <Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
                    <Text strong>Next step:</Text> open the{' '}
                    <Text strong>Helper Manifest</Text> page (sidebar Docs → Helper Manifest)
                    and look for the <Text strong>"V8 Cross-Project Template Dedup Roadmap"</Text>{' '}
                    panel — it shows the 6 cluster cards with risk tag, helper count, project list,
                    and phase. Progress bar tracks <Text code>(baseline - current) / baseline</Text>{' '}
                    duplicate reduction.
                  </Paragraph>
                </Card>

                {/* OVERRIDDEN Marker Convention */}
                <Card title={<span><BranchesOutlined style={{ color: '#722ed1' }} /> V8 OVERRIDDEN Marker Convention</span>}>
                  <Paragraph type="secondary">
                    When a project template defines the same helper name as a shared helper (e.g.,
                    project <Text code>_modal_is_open</Text> shadows the shared one), Python's
                    spliced-code execution makes the project version win. To prevent the V8 dedup
                    scanner from treating this as an unintentional duplicate, the project version
                    must carry a <Text code># OVERRIDDEN</Text> marker.
                  </Paragraph>

                  <Title level={5}>Marker Format</Title>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#722ed1' }}>
                    {V8_OVERRIDDEN_MARKER_FORMAT}
                  </pre>
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Scanner limitation"
                    description={
                      <span>
                        The manifest scanner looks for <Text code>OVERRIDDEN</Text> within{' '}
                        <Text strong>5 lines above</Text> the <Text code>def</Text> /{' '}
                        <Text code>async def</Text> line. Multi-line rationale MUST fit this 5-line
                        window, or the marker is missed and the helper is incorrectly counted as a
                        true duplicate. Dict/module-level constants (e.g.,{' '}
                        <Text code>_ICON_ALIASES</Text>) are NOT tracked — only <Text code>def</Text>{' '}
                        definitions.
                      </span>
                    }
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <Tag color="green">VALID</Tag> Reasons (rationale MUST cite one of these)
                  </Title>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V8_OVERRIDDEN_VALID_REASONS}
                    rowKey="key"
                    columns={[
                      { title: 'Reason', dataIndex: 'reason', key: 'reason', width: 200,
                        render: (v: string) => <Tag color="green">{v}</Tag> },
                      { title: 'Example', dataIndex: 'example', key: 'example' },
                      { title: 'Current Helper', dataIndex: 'helper', key: 'helper', width: 280,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <Tag color="red">INVALID</Tag> Reasons (must dedup — delete local definition)
                  </Title>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V8_OVERRIDDEN_INVALID_REASONS}
                    rowKey="key"
                    columns={[
                      { title: 'Invalid Reason', dataIndex: 'reason', key: 'reason', width: 320,
                        render: (v: string) => <Tag color="red">{v}</Tag> },
                      { title: 'Why invalid', dataIndex: 'why', key: 'why' },
                    ]}
                  />
                </Card>

                {/* Decision worked examples */}
                <Card title={<span><AimOutlined style={{ color: '#fa541c' }} /> V8 Decision Worked Examples — When to Use Shared / Override / New</span>}>
                  <Paragraph type="secondary">
                    Three concrete scenarios to disambiguate the three valid choices. Each scenario
                    shows all three options with a CORRECT/WRONG verdict and an explanation.
                  </Paragraph>
                  <Space direction="vertical" size="middle" style={{ width: '100%' }}>
                    {V8_DECISION_WORKED_EXAMPLES.map((ex) => (
                      <Card key={ex.key} size="small" type="inner" style={{ borderLeft: '4px solid #722ed1' }}>
                        <Space direction="vertical" size="small" style={{ width: '100%' }}>
                          <Paragraph style={{ marginBottom: 0 }}>
                            <Tag color="purple">Scenario {ex.key}</Tag>
                            <Text strong>{ex.scenario}</Text>
                          </Paragraph>
                          <Table
                            size="small"
                            pagination={false}
                            showHeader={true}
                            dataSource={ex.options.map((o, i) => ({ ...o, key: String(i) }))}
                            rowKey="key"
                            columns={[
                              { title: 'Option', dataIndex: 'option', key: 'option', width: 240,
                                render: (v: string) => <Text strong>{v}</Text> },
                              { title: 'Verdict', dataIndex: 'verdict', key: 'verdict', width: 100, align: 'center' as const,
                                render: (v: string) => (
                                  <Tag color={v === 'CORRECT' ? 'success' : 'error'}>{v}</Tag>
                                ) },
                              { title: 'Why', dataIndex: 'explanation', key: 'explanation' },
                            ]}
                          />
                        </Space>
                      </Card>
                    ))}
                  </Space>
                </Card>

                {/* V9 Shared-Layer Consolidation (oneforma ↔ testing_coworker) */}
                <Card title={<span><ShareAltOutlined style={{ color: '#13c2c2' }} /> V9 Shared-Layer Consolidation — oneforma ↔ testing_coworker</span>}>
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message="v9 shipped 2026-08-10 — 78.6% duplicate reduction (42 → 9)"
                    description={
                      <Paragraph style={{ margin: 0 }}>
                        31 form helpers were duplicated between{' '}
                        <Text code>oneforma/form_template.py.tpl</Text> and{' '}
                        <Text code>testing_coworker/form_template.py.tpl</Text>.
                        v9 moved <Text strong>17 identical</Text> helpers to the shared layer
                        and marked <Text strong>17 different</Text> helpers with{' '}
                        <Text code># OVERRIDDEN(v9)</Text> in testing_coworker (real
                        framework/behavioral differences). The 9 remaining duplicates are
                        baseline tech debt for v10 (flow/ups form templates not yet consolidated).
                      </Paragraph>
                    }
                  />

                  <Title level={5}>Duplicate Trajectory (v7 → v8 → v9 → v10)</Title>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_DUPLICATE_TRAJECTORY}
                    rowKey="key"
                    columns={[
                      { title: 'Phase', dataIndex: 'phase', key: 'phase', width: 200,
                        render: (v: string, r: any) => <Tag color={r.key === 'v9' ? 'success' : r.key === 'v10' ? 'default' : 'blue'}>{v}</Tag> },
                      { title: 'Date', dataIndex: 'date', key: 'date', width: 120 },
                      { title: 'Before', dataIndex: 'before', key: 'before', width: 80, align: 'center' as const },
                      { title: 'After', dataIndex: 'after', key: 'after', width: 80, align: 'center' as const,
                        render: (v: string, r: any) => <Text strong style={{ color: r.key === 'v9' ? '#52c41a' : undefined }}>{v}</Text> },
                      { title: 'Reduction', dataIndex: 'reduction', key: 'reduction', width: 100, align: 'center' as const,
                        render: (v: string, r: any) => r.key === 'v9' ? <Tag color="green">{v}</Tag> : <Text type="secondary">{v}</Text> },
                      { title: 'Note', dataIndex: 'note', key: 'note' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <Tag color="green">17 IDENTICAL</Tag> Helpers Moved to shared_ui_helpers.py.tpl
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    These 17 helpers were byte-identical between the two projects. Moved to the
                    v9 section of <Text code>shared_ui_helpers.py.tpl</Text> (L3940+). Both projects'
                    <Text code> form_executor.py HELPER_NAMES</Text> lists include these names so{' '}
                    <Text code>ExecutorBase.build()</Text> keeps them in trimmed sample_code.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_IDENTICAL_HELPERS_MOVED}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Helper', dataIndex: 'helper', key: 'helper', width: 280,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Purpose', dataIndex: 'purpose', key: 'purpose' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <Tag color="purple">17 DIFFERENT</Tag> Helpers Marked # OVERRIDDEN(v9) in testing_coworker
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    These 17 helpers have real framework/behavioral differences and were kept as
                    project-local overrides. Each carries a <Text code># OVERRIDDEN(v9)</Text> marker
                    citing one of the 5 valid reasons (see V8 OVERRIDDEN card above for reason
                    categories). Without the marker, the manifest scanner would flag them as true
                    duplicates.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_OVERRIDDEN_HELPERS}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Helper', dataIndex: 'helper', key: 'helper', width: 280,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Reason', dataIndex: 'reason', key: 'reason', width: 130,
                        render: (v: string) => <Tag color={v === 'Framework diff' ? 'geekblue' : 'orange'}>{v}</Tag> },
                      { title: 'Detail', dataIndex: 'detail', key: 'detail' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <SafetyCertificateOutlined style={{ color: '#52c41a' }} /> Reuse Rules (v9 final, R1-R7)
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    The v9 contract enforced by Check 13 (AST linter) + Check 14 (duplicate ratchet).
                    These 7 rules are the authoritative reuse policy — see{' '}
                    <Text code>.trae/specs/template-common-logic-extraction/spec.md</Text> section
                    "Reuse Rules (v9 final)" for full detail.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_REUSE_RULES}
                    rowKey="key"
                    columns={[
                      { title: 'ID', dataIndex: 'key', key: 'key', width: 60,
                        render: (v: string) => <Tag color="cyan">{v}</Tag> },
                      { title: 'Rule', dataIndex: 'rule', key: 'rule', width: 200,
                        render: (v: string) => <Text strong>{v}</Text> },
                      { title: 'Detail', dataIndex: 'detail', key: 'detail' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <CodeOutlined style={{ color: '#722ed1' }} /> Closure Variable Case Study — _match_option_text
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    <Text code>_match_option_text</Text> was originally nested inside{' '}
                    <Text code>_select_option</Text> and used closure variables{' '}
                    <Text code>_target_lower</Text> + <Text code>_target_token</Text>. Directly
                    moving it to the shared layer would have caused a runtime{' '}
                    <Text code>NameError</Text>. Rule R5 (Closure Awareness) requires modifying
                    the signature to accept closure vars as parameters with defaults — the helper
                    stays backward-compatible (defaults empty) while exposing the dependency
                    explicitly.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#722ed1' }}>
                    {V9_CLOSURE_CASE_STUDY}
                  </pre>

                  <Title level={5} style={{ marginTop: 16 }}>
                    <TeamOutlined style={{ color: '#fa541c' }} /> Merge Checklist (for 3-weeks-stale merges)
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    The project templates have not been merged with other developers' changes for
                    3 weeks. When merging back, follow this checklist to verify that the v9
                    consolidation is preserved and no new duplicates are introduced.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_MERGE_CHECKLIST}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Step', dataIndex: 'step', key: 'step' },
                      { title: 'Who', dataIndex: 'who', key: 'who', width: 80,
                        render: (v: string) => <Tag color={v === 'Auto' ? 'blue' : 'orange'}>{v}</Tag> },
                      { title: 'Tool', dataIndex: 'tool', key: 'tool', width: 320,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                    ]}
                  />

                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Why this matters for the merge"
                    description={
                      <Paragraph style={{ margin: 0 }}>
                        The 17 shared helpers and 17 OVERRIDDEN markers represent 34 deliberate
                        decisions. Without the merge checklist, a naive merge could re-introduce
                        local copies of the 17 shared helpers (Check 14 catches this as
                        NEW_DUPLICATE) or accidentally delete an OVERRIDDEN marker (Check 14 then
                        flags the helper as an unintentional duplicate). Both checks run in
                        milliseconds and protect the v9 consolidation.
                      </Paragraph>
                    }
                  />

                  <Divider style={{ margin: '24px 0' }} />

                  {/* ── P-Fix-SelectMenuItemRoute (2026-08-11) ── */}
                  <Title level={4}>
                    <ApiOutlined style={{ color: '#fa541c' }} /> Action Routing Logic
                    <Tag color="orange" style={{ marginLeft: 8, fontSize: 11 }}>P-Fix-SelectMenuItemRoute · 2026-08-11</Tag>
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 12 }}>
                    v9 post-shipping fix. Not a helper extraction — a routing-layer change that
                    affects how the shared layer is consumed by{' '}
                    <Text code>form_executor</Text> vs{' '}
                    <Text code>page_executor</Text>. Triggered by the{' '}
                    <Text code>"Select 'Testing Coworker' in project navigator"</Text> case failure.
                  </Paragraph>

                  <Title level={5}>
                    <BugOutlined style={{ color: '#ff4d4f' }} /> The Bug — select + menu_item misrouted
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    <Text code>select</Text> is an overloaded action — it serves two distinct UX
                    patterns: <Text strong>form control selection</Text> (dropdown/radio/checkbox)
                    and <Text strong>menu navigation</Text>. The routing layer disambiguates by{' '}
                    <Text code>target_type</Text>. Previously <Text code>menu_item</Text> was
                    incorrectly included in the form_action condition, causing{' '}
                    <Text code>select+menu_item</Text> to route to{' '}
                    <Text code>form_executor</Text> (which has no menu navigation logic) instead
                    of <Text code>page_executor</Text> (which has{' '}
                    <Text code>_navigate_menu</Text> fast-path).
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#ff4d4f' }}>
                    {V9_ROUTING_BUG_SUMMARY}
                  </pre>

                  <Title level={5} style={{ marginTop: 16 }}>
                    <TableOutlined style={{ color: '#1890ff' }} /> Routing Matrix (post-fix)
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    The complete action+target_type routing decision table. <Tag color="green">OK</Tag>{' '}
                    = correctly routed. <Tag color="orange">FIXED</Tag> = was bug, now fixed.{' '}
                    <Tag color="red">RISK</Tag> = potential issue (mitigated by prompt forcing{' '}
                    <Text code>context=form</Text>).
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_ROUTING_RULES}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'action + target_type', dataIndex: 'combo', key: 'combo', width: 200,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Routes To', dataIndex: 'routes', key: 'routes', width: 150,
                        render: (v: string) => <Tag color={v === 'form_executor' ? 'geekblue' : 'purple'}>{v}</Tag> },
                      { title: 'Status', dataIndex: 'status', key: 'status', width: 90,
                        render: (v: string) => {
                          const color = v === 'OK' ? 'green' : v === 'FIXED' ? 'orange' : 'red';
                          return <Tag color={color}>{v}</Tag>;
                        } },
                      { title: 'Note', dataIndex: 'note', key: 'note' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <BuildOutlined style={{ color: '#722ed1' }} /> The 3 Fixes
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    Three coordinated changes across the routing layer, template, and executor.
                    Each fix has a detailed comment block in the source file (search for{' '}
                    <Text code>P-Fix-SelectMenuItemRoute</Text>).
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_THREE_FIXES}
                    rowKey="key"
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'File', dataIndex: 'file', key: 'file', width: 280,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Lines', dataIndex: 'lines', key: 'lines', width: 120,
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Change', dataIndex: 'change', key: 'change' },
                      { title: 'Why', dataIndex: 'why', key: 'why' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <SwapOutlined style={{ color: '#13c2c2' }} /> ACTION_BLOCKS Overlap (form vs page)
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    Actions defined in <Text strong>BOTH</Text>{' '}
                    <Text code>form_executor.ACTION_BLOCKS</Text> and{' '}
                    <Text code>page_executor.ACTION_BLOCKS</Text> are the{' '}
                    <Text strong>"ambiguity zone"</Text> — routing logic must disambiguate by{' '}
                    <Text code>target_type</Text>. <Text code>testing_coworker</Text> has the most
                    overlap (6 actions) because its page_executor was extended with{' '}
                    <Text code>select</Text> + <Text code>hover</Text> +{' '}
                    <Text code>clear</Text> standalone blocks.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={V9_ACTION_BLOCKS_OVERLAP}
                    rowKey="key"
                    columns={[
                      { title: 'Project', dataIndex: 'key', key: 'key', width: 140,
                        render: (v: string) => <Text strong>{v}</Text> },
                      { title: 'Form Actions', dataIndex: 'formActions', key: 'formActions',
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Page Actions', dataIndex: 'pageActions', key: 'pageActions',
                        render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                      { title: 'Overlap', dataIndex: 'overlap', key: 'overlap', width: 200,
                        render: (v: string) => <Tag color="orange">{v}</Tag> },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>
                    <InfoCircleOutlined style={{ color: '#1890ff' }} /> Why Pure-Harness Cases Don't Trigger
                  </Title>
                  <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                    The harness case generator emits <Text code>"Click header menu 'X'"</Text> for
                    menu navigation — it does <Text strong>not</Text> use{' '}
                    <Text code>"Select 'X' in project navigator"</Text> phrasing. The bug only
                    triggers for hand-written or recorded cases where LLM standardize chooses{' '}
                    <Text code>action=select</Text> for menu navigation text.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#1890ff' }}>
                    {V9_HARNESS_NA_NOTE}
                  </pre>

                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Known remaining risk (low priority, not fixed)"
                    description={
                      <Paragraph style={{ margin: 0 }}>
                        <Text code>select + radio/checkbox/switch</Text> also routes to{' '}
                        <Text code>page_executor</Text> when LLM mis-classifies{' '}
                        <Text code>context</Text> as <Text code>"page/menu"</Text> (should be{' '}
                        <Text code>"form"</Text>). Prompt L207-209 forces{' '}
                        <Text code>context="form"</Text> for these cases, so the risk only
                        materializes on LLM misclassification. See{' '}
                        <Text code>nl_tools_registry.py</Text> L1031-1036 comment for details.
                      </Paragraph>
                    }
                  />
                </Card>

                {/* FAQ */}
                <Card title={<span><BulbOutlined /> Chained Locator FAQ</span>}>
                  <Collapse
                    items={[
                      {
                        key: '1',
                        label: 'Does Chained Locator replace the existing column-based verify logic?',
                        children: (
                          <Paragraph>
                            <Text strong>No.</Text> The column-based verify logic (using
                            <Text code> target.column</Text> + <Text code> target.row</Text>) is unchanged.
                            The Chained Locator verify scenario (<Text code>"Verify cell in [Price] column"</Text>)
                            uses an early-return delegate{' '}
                            <Text code>_verify_cell_in_column_via_chained_locator</Text> that ONLY triggers
                            when <Text code>target_type == "cell"</Text> AND
                            <Text code> container_anchor</Text> exists in the intent hint. If neither matches,
                            execution falls through to the original column-based logic —{' '}
                            <Text strong>100% backward compatible</Text>.
                          </Paragraph>
                        ),
                      },
                      {
                        key: '2',
                        label: 'Why use [] for the heading instead of regular text?',
                        children: (
                          <Paragraph>
                            The <Text code>[]</Text> marker disambiguates the heading from regular text.
                            For example: <Text code>"Click edit in ORD-001"</Text> could mean "click edit
                            inside row ORD-001" or "click the button labeled 'edit in ORD-001'".
                            The convention <Text code>"Click 'edit' icon in [ORD-001] row"</Text> makes
                            the intent unambiguous — the LLM standardizer parses it into
                            <Text code> intent_hint.target.semantic_locator.container_anchor.heading</Text>.
                          </Paragraph>
                        ),
                      },
                      {
                        key: '3',
                        label: 'What happens if the heading is not found in DOM?',
                        children: (
                          <Paragraph>
                            The chained locator uses Playwright's <Text code>:has-text()</Text> which is
                            substring-tolerant. If the heading "QA duties surcharge" is split across
                            nested spans, <Text code>h3:has-text('QA duties surcharge')</Text> still matches.
                            If still not found, the builder logs a <Text code>CAPABILITY_GAP</Text> and the
                            LLM falls back to alternative strategies (CSS class, ordinal position).
                          </Paragraph>
                        ),
                      },
                      {
                        key: '4',
                        label: 'Can I use Chained Locator with recording?',
                        children: (
                          <Paragraph>
                            <Text strong>Yes — recommended.</Text> When recording, the JS listener captures
                            the ancestor chain (up to 5 levels) and extracts the nearest h3-h6 heading as
                            <Text code> container_anchor.heading</Text>. This is stored in
                            <Text code> record_intenthint</Text> (immutable, recorder output). On execution,
                            FastPath prioritizes extracting <Text code>container_anchor</Text> from
                            <Text code> record_intenthint</Text> over re-parsing the action text — preventing
                            semantic information loss.
                          </Paragraph>
                        ),
                      },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },
          // ─── Tab 11: AI-Assisted Onboarding (P7 + P8 + P9) ───────────
          {
            key: 'ai-onboarding',
            label: (<span><EyeOutlined /> 11. AI-Assisted Onboarding</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Hero */}
                <div className={styles.hero}>
                  <div className={styles.heroInner}>
                    <div className={styles.heroBadge}>
                      <i className="fas fa-robot" style={{ color: '#1890ff' }} /> v6 P7 + P8 + P9 · Shipped 2026-07-19
                    </div>
                    <h1 className={styles.heroTitle}>AI-Assisted Onboarding</h1>
                    <div className={styles.heroSubtitle}>
                      Discover before you code · Impact before you change
                    </div>
                    <p className={styles.heroDesc}>
                      Three dev-time artifacts (<Text code>helper_manifest.json</Text>,
                      <Text code> test_impact_map.json</Text>, and the
                      <Text code> /helper-manifest</Text> page) let a new PM/BA see exactly
                      what helpers already exist, where they are used, and which cases will be
                      impacted by changes — turning onboarding from "read the codebase" into
                      "read the dashboard". <strong>5 seconds vs 4-6 hours</strong> for the
                      first project overview.
                    </p>
                    <div className={styles.heroMetaRow}>
                      <span className={`${styles.tag} ${styles.tagBlue}`}>
                        <i className="fas fa-bolt" /> 223 helpers auto-discovered
                      </span>
                      <span className={`${styles.tag} ${styles.tagGreen}`}>
                        <i className="fas fa-share-alt" /> 22 cross-project shared
                      </span>
                      <span className={`${styles.tag} ${styles.tagPurple}`}>
                        <i className="fas fa-project-diagram" /> 21 templates scanned
                      </span>
                      <span className={`${styles.tag} ${styles.tagOrange}`}>
                        <i className="fas fa-clock" /> 5s to first overview
                      </span>
                      <span className={`${styles.tag} ${styles.tagMagenta}`}>
                        <i className="fas fa-shield-alt" /> 100% backward compatible
                      </span>
                    </div>
                  </div>
                </div>

                {/* Overview Diagram */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ClusterOutlined style={{ color: '#1677ff' }} /> P7 + P8 + P9 at a Glance
                  </Title>
                  <Paragraph type="secondary">
                    Three artifacts, one pipeline: <Text strong>P7</Text> scans templates →
                    <Text strong> P8</Text> cross-references cases →
                    <Text strong> P9</Text> renders them in a Fluent-style UI page.
                    All three run automatically at MCP startup; no manual trigger needed.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>
                    {AI_ONBOARDING_OVERVIEW_DIAGRAM}
                  </pre>
                </Card>

                {/* Workflow Diagram */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ProjectOutlined style={{ color: '#52c41a' }} /> 5-Step AI-Assisted Workflow
                  </Title>
                  <Paragraph type="secondary">
                    Every new project owner follows the same 5-step loop:
                    discover → decide → develop → analyze impact → sign off.
                    Each step is enabled by an artifact that the system generates for you.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#389e0d' }}>
                    {AI_ONBOARDING_FLOW_DIAGRAM}
                  </pre>
                </Card>

                {/* Stats Table */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <BarChartOutlined style={{ color: '#722ed1' }} /> Live Manifest Stats (v6 Implementation)
                  </Title>
                  <Paragraph type="secondary">
                    Real numbers from the current MCP deployment. These stats regenerate
                    automatically on every MCP restart, so they always reflect the current
                    state of <Text code>src/mcp_server/projects/*.py.tpl</Text> files.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={MANIFEST_STATS_TABLE}
                    columns={[
                      { title: 'Metric', dataIndex: 'metric', key: 'metric',
                        render: (text: string) => <Text strong>{text}</Text> },
                      { title: 'Value', dataIndex: 'value', key: 'value', width: 100,
                        render: (text: string) => <Tag color="blue">{text}</Tag> },
                      { title: 'Insight', dataIndex: 'insight', key: 'insight' },
                    ]}
                  />
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="How to verify yourself"
                    description={
                      <Paragraph style={{ margin: 0 }}>
                        Open <Text code>http://localhost:8002/api2/helper-manifest</Text> in a browser,
                        or navigate to <Text strong>Docs → Helper Manifest</Text> in the sidebar.
                        The same stats appear as 4 cards at the top of the page.
                      </Paragraph>
                    }
                  />
                </Card>

                {/* Scenario Comparison */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ThunderboltOutlined style={{ color: '#fa541c' }} /> Before vs After P9: Real Scenarios
                  </Title>
                  <Paragraph type="secondary">
                    Concrete time-savings across four onboarding personas. Numbers are from
                    the OneForma case study (17 pages, 223 helpers).
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={AI_ONBOARDING_SCENARIOS}
                    columns={[
                      { title: 'Persona', dataIndex: 'persona', key: 'persona', width: 110,
                        render: (text: string) => <Tag color="cyan">{text}</Tag> },
                      { title: 'Scenario', dataIndex: 'scenario', key: 'scenario' },
                      { title: 'Before P9', dataIndex: 'withoutP9', key: 'withoutP9',
                        render: (text: string) => <Text type="danger">{text}</Text> },
                      { title: 'With P9', dataIndex: 'withP9', key: 'withP9',
                        render: (text: string) => <Text type="success">{text}</Text> },
                      { title: 'Time Saved', dataIndex: 'timeSaved', key: 'timeSaved', width: 200,
                        render: (text: string) => <Tag color="green">{text}</Tag> },
                    ]}
                  />
                </Card>

                {/* Quick Access */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <AimOutlined style={{ color: '#eb2f96' }} /> Quick Access
                  </Title>
                  <Paragraph type="secondary">
                    Three ways to access the AI-Assisted Onboarding artifacts:
                  </Paragraph>
                  <Collapse
                    ghost
                    items={[
                      {
                        key: '1',
                        label: '1. UI Page (recommended for PM/BA)',
                        children: (
                          <Paragraph>
                            Sidebar <Text strong>Docs → Helper Manifest</Text> or directly
                            <Text code> http://localhost:5173/helper-manifest</Text>.
                            <br />
                            Features: 4 stat cards, filter tabs (All / Shared / Overridden / Orphan),
                            search by helper name, project dropdown filter, expandable cards with
                            code snippets, side-by-side override comparison, orphan hints,
                            related case_id chips.
                          </Paragraph>
                        ),
                      },
                      {
                        key: '2',
                        label: '2. MCP REST Endpoint (for Devs/QA)',
                        children: (
                          <Paragraph>
                            <Text code>GET http://localhost:8002/api2/helper-manifest</Text>
                            <br />
                            Returns full JSON payload:
                            <Text code>{'{ status, manifest, impact_map, stats, generated_at, errors }'}</Text>.
                            <br />
                            Also available via FastAPI at port 8000:
                            <Text code>GET http://localhost:8000/api/helper-manifest</Text>.
                            <br />
                            Read-only, no auth required, no backend write operations.
                          </Paragraph>
                        ),
                      },
                      {
                        key: '3',
                        label: '3. Raw JSON Files (for Diff Review)',
                        children: (
                          <Paragraph>
                            After MCP startup, two JSON files are written to disk:
                            <ul>
                              <li><Text code>CN_Digital_AITesting_MCPPlaywrightCMP/helper_manifest.json</Text></li>
                              <li><Text code>CN_Digital_AITesting_MCPPlaywrightCMP/test_impact_map.json</Text></li>
                            </ul>
                            Commit these to git for PR review. The diff shows exactly which helpers
                            were added/removed/changed — making code review of new project onboarding
                            a 1-minute scan instead of a 30-minute code walk-through.
                          </Paragraph>
                        ),
                      },
                    ]}
                  />
                </Card>

                {/* Checklist */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <CheckCircleTwoTone twoToneColor="#52c41a" /> AI-Assisted Onboarding Checklist
                  </Title>
                  <Paragraph type="secondary">
                    Before declaring a new project "onboarded", verify these items:
                  </Paragraph>
                  <Collapse
                    ghost
                    defaultActiveKey="1"
                    items={[
                      {
                        key: '1',
                        label: 'Pre-flight: discover what exists',
                        children: (
                          <ul>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Opened <Text code>/helper-manifest</Text> and reviewed stats.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Filtered by Project = my new project; confirmed 0 existing helpers.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Checked "Shared" tab for reusable helpers I should not re-implement.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Checked "Orphan" tab for helpers I might want to revive or delete.</li>
                          </ul>
                        ),
                      },
                      {
                        key: '2',
                        label: 'In-flight: integrate and verify',
                        children: (
                          <ul>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Created new <Text code>.py.tpl</Text> files in <Text code>src/mcp_server/projects/{`{project}`}/</Text>.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Restarted MCP Server; manifest auto-regenerated.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Re-opened <Text code>/helper-manifest</Text>; new helpers appear under my project.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Committed <Text code>helper_manifest.json</Text> diff in PR.</li>
                          </ul>
                        ),
                      },
                      {
                        key: '3',
                        label: 'Post-flight: impact analysis and sign-off',
                        children: (
                          <ul>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Clicked each new helper card; reviewed "Related cases" list.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Ran regression suite covering all related case_ids.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> Committed <Text code>test_impact_map.json</Text> diff in PR.</li>
                            <li><CheckOutlined style={{ color: '#52c41a' }} /> PM/BA reviewed JSON diffs for traceability (no code reading required).</li>
                          </ul>
                        ),
                      },
                    ]}
                  />
                </Card>

                {/* FAQ */}
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <BulbOutlined style={{ color: '#faad14' }} /> FAQ
                  </Title>
                  <Collapse
                    ghost
                    items={[
                      {
                        key: '1',
                        label: 'Does P7-P9 affect runtime performance?',
                        children: (
                          <Paragraph>
                            <Text strong>No.</Text> All three phases are <Text strong>dev-time only</Text>.
                            The manifest and impact map are generated at MCP startup and written to disk;
                            they are never read by the runtime step executor. Page load is the only
                            additional cost, and it is opt-in (only loads when you navigate to
                            <Text code> /helper-manifest</Text>).
                          </Paragraph>
                        ),
                      },
                      {
                        key: '2',
                        label: 'What if the manifest is missing or stale?',
                        children: (
                          <Paragraph>
                            The page shows an error banner with the failure reason. The MCP log at
                            <Text code>logs/mcp-{`{date}.log`}</Text> will contain a
                            <Text code>[P7] helper_manifest.json generation failed (non-fatal)</Text> warning.
                            Restarting MCP regenerates the manifest. Runtime is never affected.
                          </Paragraph>
                        ),
                      },
                      {
                        key: '3',
                        label: 'Can I trigger manifest regeneration without restarting MCP?',
                        children: (
                          <Paragraph>
                            Not yet. The manifest is generated at lifespan startup. To regenerate,
                            restart MCP (<Text code>Stop-Process -Id {`{PID}`} -Force</Text> then
                            <Text code> python main.py</Text>). This is acceptable for dev-time artifacts.
                            A runtime refresh endpoint is a P2 enhancement.
                          </Paragraph>
                        ),
                      },
                      {
                        key: '4',
                        label: 'Are helper_manifest.json and test_impact_map.json safe to commit?',
                        children: (
                          <Paragraph>
                            <Text strong>Yes — recommended.</Text> They are deterministic (same input → same output),
                            contain no secrets, and make PR review of onboarding changes trivial.
                            The diff is the single source of truth for "what helpers were added/removed".
                          </Paragraph>
                        ),
                      },
                      {
                        key: '5',
                        label: 'How does this interact with the FastPath closed-loop delete?',
                        children: (
                          <Paragraph>
                            Independent. FastPath closed-loop delete (see Tab 4) modifies the
                            <Text code> CapabilityLearned</Text> table at runtime. P8's
                            <Text code> test_impact_map.json</Text> reads that table at MCP startup.
                            So after a FastPath delete + restart, the impact map will show the
                            updated (shorter) case list for that helper. The two systems are
                            decoupled but complementary.
                          </Paragraph>
                        ),
                      },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },
          // ─── Tab 12: Variable Anchoring for Table Verify ───────────────
          {
            key: 'variable-anchoring',
            label: (<span><BranchesOutlined /> 12. Variable Anchoring</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Hero */}
                <div className={styles.hero}>
                  <div className={styles.heroInner}>
                    <div className={styles.heroBadge}>
                      <BranchesOutlined /> Tips &middot; Variable Anchoring
                    </div>
                    <h1 className={styles.heroTitle}>Variable Anchoring for Table Verify</h1>
                    <div className={styles.heroSubtitle}>
                      Verify a newly created row appears in the <em>correct</em> table on a multi-table page
                    </div>
                    <p className={styles.heroDesc}>
                      Use a variable value scoped by a <code>[]</code> container heading to disambiguate
                      which table to scan. The system locates the heading, walks up to its container,
                      and scans only the table inside that container — ignoring other tables on the same
                      page (e.g., the <code>Adjustors</code> table vs. the <code>Service Details</code> table).
                    </p>
                    <div className={styles.heroMetaRow}>
                      <span className={`${styles.tag} ${styles.tagBlue}`}>
                        <i className="fas fa-crosshairs" /> Multi-Table Pages
                      </span>
                      <span className={`${styles.tag} ${styles.tagGreen}`}>
                        <i className="fas fa-check-circle" /> Exists-Semantics
                      </span>
                      <span className={`${styles.tag} ${styles.tagPurple}`}>
                        <i className="fas fa-keyboard" /> NL Syntax
                      </span>
                    </div>
                  </div>
                </div>

                {/* Card 1: Syntax */}
                <Card className={styles.sectionCard} id="va-syntax">
                  <div className={styles.sectionHeader}>
                    <span className={styles.sectionIcon}>
                      <i className="fas fa-code" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      1. The Variable Anchoring Syntax
                    </Title>
                  </div>
                  <Paragraph>
                    Write the verify step as plain English with a <code>{'{variable}'}</code> placeholder
                    wrapped in <code>[]</code> brackets, followed by <code>in [Container Heading]</code>.
                    The system resolves the variable, then scans only the table whose section/card/fieldset
                    heading matches.
                  </Paragraph>
                  <pre className={styles.codeBlockDark}>
                    <code>{`Verify [{variable}] in [Container Heading]`}</code>
                  </pre>
                  <Space direction="vertical" size="small" style={{ width: '100%', marginTop: 12 }}>
                    <Text>
                      <Tag color="blue">{`{variable}`}</Tag> a builtin (<code>{'{random}'}</code>,{' '}
                      <code>{'{timestamp}'}</code>) or a custom variable defined in TestCaseVariables.
                    </Text>
                    <Text>
                      <Tag color="blue">[Container Heading]</Tag> the visible heading or legend text of
                      the container that wraps the target table.
                    </Text>
                  </Space>
                </Card>

                {/* Card 2: Example */}
                <Card className={styles.sectionCard} id="va-example">
                  <div className={styles.sectionHeader}>
                    <span className={styles.sectionIcon}>
                      <i className="fas fa-flask" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      2. Example: centrifuge_pricing Service Details
                    </Title>
                  </div>
                  <Paragraph>
                    A typical create-then-verify flow. Step 1 fills a unique value into the form,
                    step 2 saves, step 3 verifies the value appears in the correct table.
                  </Paragraph>
                  <Text strong>Test steps (write these in your test case):</Text>
                  <pre className={styles.codeBlockDark} style={{ marginTop: 8 }}>
                    <code>{`1. Fill 'test'{random} into the Name input
2. Click 'Save'
3. Verify ['test'{random}] in [Service Details]`}</code>
                  </pre>
                  <Paragraph style={{ marginTop: 12 }}>
                    After the variable is resolved, step 3 becomes{' '}
                    <Text code style={{ color: '#0078d4' }}>
                      Verify ['test'608474] in [Service Details]
                    </Text>
                    . The system:
                  </Paragraph>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <Text>
                      <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                        <CheckOutlined />
                      </Tag>
                      Locates the <code>&quot;Service Details&quot;</code> heading on the page
                    </Text>
                    <Text>
                      <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                        <CheckOutlined />
                      </Tag>
                      Walks up ancestors to find the smallest container holding a table
                    </Text>
                    <Text>
                      <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                        <CheckOutlined />
                      </Tag>
                      Scans only that table&apos;s rows for the value{' '}
                      <code>&quot;'test'608474&quot;</code>
                    </Text>
                    <Text>
                      <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                        <CheckOutlined />
                      </Tag>
                      Ignores other tables on the same page (e.g., <code>Adjustors</code>)
                    </Text>
                  </Space>
                </Card>

                {/* Card 3: intent_hint JSON */}
                <Card className={styles.sectionCard} id="va-intent">
                  <div className={styles.sectionHeader}>
                    <span className={styles.sectionIcon}>
                      <i className="fas fa-brain" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      3. intent_hint JSON (LLM standardizer output)
                    </Title>
                  </div>
                  <Paragraph>
                    The LLM standardizer produces this JSON from the NL step. The{' '}
                    <code>container_anchor.heading</code> is the key field — without it, the
                    verifier falls back to the first table on the page.
                  </Paragraph>
                  <pre className={styles.codeBlockDark}>
                    <code>{`{
  "context": "table",
  "action": "verify",
  "target_type": "row",
  "value": "'test'{random}",
  "expected": true,
  "container_anchor": {
    "heading": "Service Details",
    "container_type": "container"
  }
}`}</code>
                  </pre>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="PascalCase normalization"
                    description={
                      <span>
                        If <code>container_anchor</code> sub-fields arrive in PascalCase (e.g.,
                        <code>{`{"Heading":"Service Details","Container_type":"container"}`}</code>),
                        the system normalizes them to camelCase automatically. This happens when
                        the test step comes from <code>TestCaseEntity</code> (Run Standard mode)
                        rather than LLM-standardized (<code>Run From Start</code> mode).
                      </span>
                    }
                  />
                </Card>

                {/* Card 4: Exists-semantics */}
                <Card className={styles.sectionCard} id="va-semantics">
                  <div className={styles.sectionHeader}>
                    <span className={styles.sectionIcon}>
                      <i className="fas fa-balance-scale" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      4. Exists-Semantics (single-token + container_anchor)
                    </Title>
                  </div>
                  <Paragraph>
                    When the verify step has a <strong>single value token</strong> AND a{' '}
                    <strong>container_anchor.heading</strong>, the verifier uses exists-semantics:
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: '1', scenario: '1 matching row found', result: 'PASS', note: 'The newly created row is present' },
                      { key: '2', scenario: '0 matching rows', result: 'FAIL', note: 'Data not saved or in the wrong table' },
                      { key: '3', scenario: 'Other pre-existing rows', result: 'IGNORED', note: 'Not treated as mismatches' },
                    ]}
                    columns={[
                      { title: 'Scenario', dataIndex: 'scenario', key: 'scenario' },
                      {
                        title: 'Result',
                        dataIndex: 'result',
                        key: 'result',
                        render: (v: string) => {
                          const color = v === 'PASS' ? 'green' : v === 'FAIL' ? 'red' : 'default';
                          return <Tag color={color}>{v}</Tag>;
                        },
                      },
                      { title: 'Note', dataIndex: 'note', key: 'note' },
                    ]}
                  />
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="container_anchor is the signal"
                    description={
                      <span>
                        Without <code>container_anchor</code>, a single-token verify uses{' '}
                        <strong>all-match</strong> semantics (mismatched rows cause failure).
                        With <code>container_anchor</code>, it uses <strong>exists</strong> semantics
                        (1 match = pass). This is how the system distinguishes{' '}
                        &quot;the new data exists in this table&quot; (exists) from{' '}
                        &quot;every row in this table must match&quot; (all-match).
                      </span>
                    }
                  />
                </Card>

                {/* Card 5: When to use / NOT to use */}
                <Card className={styles.sectionCard} id="va-when">
                  <div className={styles.sectionHeader}>
                    <span className={styles.sectionIcon}>
                      <i className="fas fa-clipboard-check" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      5. When to Use (and Not to Use) Variable Anchoring
                    </Title>
                  </div>
                  <Space direction="vertical" size="large" style={{ width: '100%' }}>
                    <div>
                      <Text strong>
                        <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                          <CheckOutlined />
                        </Tag>
                        Use variable anchoring when:
                      </Text>
                      <Space direction="vertical" size="small" style={{ width: '100%', marginTop: 8 }}>
                        <Text>
                          <Tag color="blue" style={{ minWidth: 0, padding: '0 6px' }}>
                            <i className="fas fa-plus" />
                          </Tag>
                          After creating a record, verify it appears in a specific table on a multi-table page
                        </Text>
                        <Text>
                          <Tag color="blue" style={{ minWidth: 0, padding: '0 6px' }}>
                            <i className="fas fa-plus" />
                          </Tag>
                          After editing a record, verify the new value is saved in the correct section
                        </Text>
                        <Text>
                          <Tag color="blue" style={{ minWidth: 0, padding: '0 6px' }}>
                            <i className="fas fa-plus" />
                          </Tag>
                          When the page has several tables with similar columns but different headings
                        </Text>
                      </Space>
                    </div>
                    <div>
                      <Text strong>
                        <Tag color="red" style={{ minWidth: 0, padding: '0 6px' }}>
                          <ExclamationCircleOutlined />
                        </Tag>
                        Do NOT use variable anchoring when:
                      </Text>
                      <Space direction="vertical" size="small" style={{ width: '100%', marginTop: 8 }}>
                        <Text>
                          <Tag color="red" style={{ minWidth: 0, padding: '0 6px' }}>
                            <i className="fas fa-minus" />
                          </Tag>
                          Verifying that a table filter shows ONLY matching rows — use{' '}
                          <Text code>&quot;table filters to show only ...&quot;</Text> instead
                        </Text>
                        <Text>
                          <Tag color="red" style={{ minWidth: 0, padding: '0 6px' }}>
                            <i className="fas fa-minus" />
                          </Tag>
                          Verifying row count or sort order — use <Text code>row_count</Text> /{' '}
                          <Text code>sort_order</Text> assertions
                        </Text>
                        <Text>
                          <Tag color="red" style={{ minWidth: 0, padding: '0 6px' }}>
                            <i className="fas fa-minus" />
                          </Tag>
                          Verifying a cell value in a specific column — use{' '}
                          <Text code>table_cell</Text> assertion with row + column
                        </Text>
                      </Space>
                    </div>
                  </Space>
                </Card>

                {/* Card 6: Cross-project applicability */}
                <Card className={styles.sectionCard} id="va-cross-project">
                  <div className={styles.sectionHeader}>
                    <span className={styles.sectionIcon}>
                      <i className="fas fa-project-diagram" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      6. Cross-Project Applicability
                    </Title>
                  </div>
                  <Paragraph>
                    Variable anchoring is implemented in the shared verify runtime, so all 5 projects
                    benefit automatically. The signal (<code>container_anchor.heading</code>) is
                    project-agnostic — only the heading text changes per project.
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', project: 'centrifuge_pricing', example: "Verify ['test'608474] in [Service Details]" },
                      { key: '2', project: 'oneforma', example: "Verify 'E2E' in [User List]" },
                      { key: '3', project: 'flow', example: "Verify ['test'123] in [Process List]" },
                      { key: '4', project: 'ups', example: "Verify ['test'456] in [Rate Card]" },
                      { key: '5', project: 'intune', example: "Verify ['test'789] in [Device List]" },
                    ]}
                    columns={[
                      { title: 'Project', dataIndex: 'project', key: 'project', render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'Example NL step', dataIndex: 'example', key: 'example', render: (v: string) => <Text code style={{ color: '#0078d4' }}>{v}</Text> },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },
          // ─── Tab 13: Harness (AI-Facing Context) ─────────────────────
          {
            key: 'harness',
            label: (<span><BulbOutlined /> 13. Harness</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                {/* Hero */}
                <div className={styles.hero}>
                  <div className={styles.heroInner}>
                    <div className={styles.heroBadge}>
                      <BulbOutlined /> AI-Facing Context · Harness Architecture
                    </div>
                    <h1 className={styles.heroTitle}>Harness: Distiller + Safety Net</h1>
                    <div className={styles.heroSubtitle}>
                      The engineering bridge between AI intelligence and business stability
                    </div>
                    <p className={styles.heroDesc}>
                      Harness = AI 智能的&ldquo;蒸馏器&rdquo; + 业务稳定的&ldquo;安全网&rdquo;.
                      It distills fuzzy AI intelligence into deterministic, repeatable, auditable,
                      and fixable business facts through 5 semantic layers, a quality-gate loop,
                      and a low-friction fix loop. <strong>This tab is the AI tool&apos;s quick-start guide</strong>:
                      read it to understand why the harness exists, how failed cases are handled,
                      and where to find unified debug context.
                    </p>
                    <div className={styles.heroMetaRow}>
                      <span className={`${styles.tag} ${styles.tagBlue}`}>
                        <i className="fas fa-filter" /> 5-Layer Distillation
                      </span>
                      <span className={`${styles.tag} ${styles.tagGreen}`}>
                        <i className="fas fa-shield-alt" /> Quality Gate Loop
                      </span>
                      <span className={`${styles.tag} ${styles.tagPurple}`}>
                        <i className="fas fa-wrench" /> Single-Command Fix
                      </span>
                      <span className={`${styles.tag} ${styles.tagOrange}`}>
                        <i className="fas fa-bug" /> Debug Hell Ends Here
                      </span>
                    </div>
                  </div>
                </div>

                {/* AI tool guidance */}
                <Alert
                  type="info"
                  showIcon
                  message="AI tools: read .trae/rules/harness-architecture.md for the canonical context"
                  description={
                    <span>
                      This tab is a human-facing visual summary. The canonical AI-facing context is
                      <Text code> .trae/rules/harness-architecture.md </Text>
                      — it includes implementation status markers (✅ Shipped / 🔬 Spec&apos;d / 💡 Aspirational)
                      so you can distinguish what exists from what is planned. <strong>Do NOT invoke
                      fix_loop commands</strong> — the module is spec&apos;d but not yet implemented.
                    </span>
                  }
                />

                {/* Card 1: Distiller + Safety Net */}
                <Card className={styles.sectionCard} id="harness-distiller">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                      <i className="fas fa-filter" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      1. Distiller + Safety Net — Core Identity
                    </Title>
                  </div>
                  <Paragraph>
                    <Text strong>Harness is NOT a &ldquo;generator + validator + importer&rdquo; combo.</Text>{' '}
                    It is the engineering bridge between AI intelligence and business stability:
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12, lineHeight: 1.6, color: '#096dd9', margin: '12px 0' }}>{`AI Intelligence (flexible, fuzzy, context-aware)
                    ↓
                Harness
                    ↓
Business Stability (deterministic, repeatable, auditable, fixable)`}</pre>
                  <Title level={5} style={{ marginTop: 16 }}>The 5-Layer Distillation Funnel</Title>
                  <Paragraph type="secondary">
                    Each layer distills AI fuzziness into business determinism. Every layer clamps
                    AI intelligence between business intent (above) and a deterministic execution
                    framework (below).
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: 'L0', layer: 'L0 — Source Code (AST rules)', aiInput: 'LLM understands rule semantics', distilled: 'Structured JSON business rules (not natural language)' },
                      { key: 'L0.5', layer: 'L0.5 — Documentation (MD rules)', aiInput: 'LLM understands doc constraints', distilled: 'Structured JSON business rules' },
                      { key: 'L1', layer: 'L1 — Intent (intent_hints)', aiInput: 'LLM understands "click save" = save_intent', distilled: 'Deterministic intent → Executor type mapping' },
                      { key: 'L2', layer: 'L2 — Snapshot (DOM)', aiInput: 'LLM understands page structure', distilled: 'DOM-extracted component inventory' },
                      { key: 'L3', layer: 'L3 — Templates (.py.tpl)', aiInput: 'LLM writes Playwright code', distilled: 'Reusable .py.tpl templates' },
                    ]}
                    columns={[
                      { title: 'Layer', dataIndex: 'layer', key: 'layer', render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'What AI Provides', dataIndex: 'aiInput', key: 'aiInput' },
                      { title: 'What Harness Distills To', dataIndex: 'distilled', key: 'distilled', render: (v: string) => <Text strong>{v}</Text> },
                    ]}
                  />
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="What full AI intelligence utilization means"
                    description="NOT 'let AI write whatever code it wants.' AI understands intent, generates semantically-aligned cases, assists failure classification and repair — but every step has guardrails: semantic layer, supervision gate, fix loop, original-intent preservation."
                  />
                </Card>

                {/* Card 2: Quality Gate Loop */}
                <Card className={styles.sectionCard} id="harness-quality-gate">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                      <i className="fas fa-shield-alt" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      2. Quality Gate Loop — No Silent Discard
                    </Title>
                  </div>
                  <Paragraph>
                    Every generated case passes through a quality gate (<Text code>dry_run_audit</Text> +{' '}
                    <Text code>self_verify</Text>). Failed cases are <Text strong>classified</Text>{' '}
                    and routed to a fix loop — never silently discarded, because a failed case
                    represents a real test intent the current semantic layer cannot yet satisfy.
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9', margin: '12px 0' }}>{`AI generates case
    ↓
Harness validates (dry_run_audit + self_verify)
    ├─ PASS → Library (stable, executable, auditable)
    └─ FAIL → Classify (A/B/C/D/E) → Fix Loop → Re-validate → Library`}</pre>
                  <Title level={5} style={{ marginTop: 16 }}>Root-Cause Classification (A-E)</Title>
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: 'A', cls: 'A', name: 'Case description', color: 'orange', fixLayer: 'case_generator (LLM regen)', auto: 'Semi-auto', desc: 'Action verb / label / API-route mismatch — LLM regenerates with original_intent preserved; human reviews diff' },
                      { key: 'B', cls: 'B', name: 'Semantic layer', color: 'blue', fixLayer: 'intent_hints.json / snapshot.json', auto: 'Manual', desc: 'target_type / menu_path / container_anchor / label-registry mismatch — extend the semantic layer' },
                      { key: 'C', cls: 'C', name: 'Locator strategy', color: 'purple', fixLayer: 'locator_strategies.py', auto: 'Manual', desc: 'Template/locator cannot locate element — extend locator strategies (container anchor, chained, row var)' },
                      { key: 'D', cls: 'D', name: 'Variable system', color: 'green', fixLayer: 'BuiltinVariableManager', auto: 'Auto', desc: '{timestamp} / {random} not recognized — variable_injector.auto_fix() runs inline during pipeline' },
                      { key: 'E', cls: 'E', name: 'Unknown', color: 'red', fixLayer: 'failed_cases_pending_review.json', auto: 'Manual', desc: 'Multiple checks fail / pattern unclear — human review with full unified_debug_console.json context' },
                    ]}
                    columns={[
                      { title: 'Class', dataIndex: 'cls', key: 'cls', width: 60, render: (v: string, r: any) => <Tag color={r.color}>{v}</Tag> },
                      { title: 'Root Cause', dataIndex: 'name', key: 'name', render: (v: string, r: any) => <Tag color={r.color}>{v}</Tag> },
                      { title: 'Fix Layer', dataIndex: 'fixLayer', key: 'fixLayer', render: (v: string) => <Text code>{v}</Text> },
                      { title: 'Auto', dataIndex: 'auto', key: 'auto', width: 90, render: (v: string) => {
                        const c = v === 'Auto' ? 'green' : v === 'Semi-auto' ? 'orange' : 'default';
                        return <Tag color={c}>{v}</Tag>;
                      } },
                      { title: 'Detail', dataIndex: 'desc', key: 'desc' },
                    ]}
                  />
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="No silent discard — every failed case has a clear next action"
                    description="A failed case represents a real test intent. Classification routes it to the right fix path; if auto-fix fails 3×, it escalates to E (human review) with full debug context — never dropped. Business stability means: failures are classifiable (A-E), traceable (failed_cases_pending_review.json), fixable (clear path), verifiable (re-run dry_run_audit), and experience accumulates (fixing B/C extends the semantic layer for future cases)."
                  />
                </Card>

                {/* Card 3: Fix Loop Commands */}
                <Card className={styles.sectionCard} id="harness-fix-loop">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                      <i className="fas fa-wrench" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      3. Fix Loop — Harness Auto-Heal System <Tag color="green">Shipped</Tag>
                    </Title>
                  </div>
                  <Paragraph>
                    The harness&apos;s final test: <Text strong>is the fix cost low enough that the team
                    will follow the loop instead of taking shortcuts?</Text> If extending the semantic
                    layer requires editing 5 files + running 3 commands + waiting 10 minutes,
                    developers will bypass the loop — and the harness loses its meaning.
                  </Paragraph>
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message="Implementation status: shipped (Phase 3 Task 13)"
                    description={(
                      <span>
                        The auto_healer module IS shipped at{' '}
                        <Text code>semantic_harness._80_heal.auto_healer</Text>. It runs
                        automatically in pipeline Step 6g after feedback_classifier (Step 6d)
                        classifies failures. The A-E classification logic is shipped via{' '}
                        <Text code>feedback_classifier.py</Text> with 9 classifications (including
                        the NEW routing_error class 9, added 2026-08-11).{' '}
                        <Text strong>74 unit tests pass</Text> covering feedback_classifier +
                        auto_healer + executor_routing_knowledge.
                      </span>
                    )}
                  />
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: 'A', cls: 'A', color: 'orange', cmd: 'python -m semantic_harness._80_heal.auto_healer --project <name>', what: 'Class A (case_desc): case_generator re-invoke with patched description (stub — real invocation in later phase)', auto: 'Semi-auto' },
                      { key: 'B', cls: 'B', color: 'blue', cmd: 'python -m semantic_harness._80_heal.auto_healer --project <name>', what: 'Class B (semantic): semantic_extender for missing intent_hints (stub — real invocation in later phase)', auto: 'Manual' },
                      { key: 'C', cls: 'C', color: 'purple', cmd: 'python -m semantic_harness._80_heal.auto_healer --project <name>', what: 'Class C (locator/routing): locator_extender for EAD miss OR routing_layer_fix for routing_error (REAL — returns concrete fix suggestion from executor_routing_knowledge.py)', auto: 'Manual' },
                      { key: 'D', cls: 'D', color: 'green', cmd: 'python -m semantic_harness._80_heal.auto_healer --project <name>', what: 'Class D (env/timeout): auto-retry with 2x timeout (stub — real invocation in later phase)', auto: 'Auto' },
                      { key: 'E', cls: 'E', color: 'red', cmd: 'See review_queue.json', what: 'Class E (unknown) + Class C routing_error: manual review required. Cases queued in review_queue.json with full debug context + concrete fix suggestion in `detail` field.', auto: 'Manual' },
                    ]}
                    columns={[
                      { title: 'Class', dataIndex: 'cls', key: 'cls', width: 60, render: (v: string, r: any) => <Tag color={r.color}>{v}</Tag> },
                      { title: 'Command', dataIndex: 'cmd', key: 'cmd', render: (v: string) => <Text code copyable style={{ color: '#0078d4' }}>{v}</Text> },
                      { title: 'What It Does', dataIndex: 'what', key: 'what' },
                      { title: 'Auto', dataIndex: 'auto', key: 'auto', width: 90, render: (v: string) => {
                        const c = v === 'Auto' ? 'green' : v === 'Semi-auto' ? 'orange' : 'default';
                        return <Tag color={c}>{v}</Tag>;
                      } },
                    ]}
                  />
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="routing_error (Class 9, letter C) — NEW 2026-08-11"
                    description={(
                      <span>
                        Added after P-Fix-SelectMenuItemRoute bug: <Text code>select+menu_item</Text> was
                        misrouted to form_executor instead of page_executor. The fix target is{' '}
                        <Text code>nl_tools_registry.py _is_form_action</Text> — NOT templates/locators.
                        Consult <Text code>executor_routing_knowledge.py</Text> for ACTION_AMBIGUITY_ZONE +
                        ROUTING_RULES + FIX_DECISION_TREE. These cases return healed=false with a concrete
                        fix suggestion, queued in review_queue.json. See Home Report → Pipeline Run Report →
                        Section 11 &ldquo;Failure Classification&rdquo; for the visual breakdown.
                      </span>
                    )}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="Low-friction requirement"
                    description="Each fix classification has a single-command workflow. After 3 failed auto-retries (class D), the case escalates to E (human review) — preventing infinite loops. Manual edits are detected (MD5 mismatch with generated_cases_v2.json) and logged as a WARNING: the proper path is easy enough that bypassing is more effort than following."
                  />
                </Card>

                {/* Card 4: Semantic Layer Architecture */}
                <Card className={styles.sectionCard} id="harness-semantic-layer">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                      <i className="fas fa-bug" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      4. Semantic Layer Architecture — Debug Hell Ends Here
                    </Title>
                  </div>
                  <Paragraph>
                    The harness maintains two semantic layers. The <Text strong>generate-time layer</Text>{' '}
                    captures intent, snapshot, and templates before cases run. The{' '}
                    <Text strong>runtime layer</Text> captures what actually happened during execution.
                    The <Text code>runtime_enricher</Text> bridges them into a single file —{' '}
                    <Text code>unified_debug_console.json</Text> — ending the &ldquo;debug hell&rdquo; of
                    manually joining multiple DB tables.
                  </Paragraph>
                  <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginTop: 12 }}>
                    <Card size="small" type="inner" style={{ flex: '1 1 320px', minWidth: 280, background: '#f6faff' }} title={<span><i className="fas fa-cog" style={{ color: '#0066ff' }} /> Generate-Time Layer</span>}>
                      <Space direction="vertical" size="small" style={{ width: '100%' }}>
                        <Text><Tag color="blue">L1</Tag> <Text code>intent_hints.json</Text> — what users can do</Text>
                        <Text><Tag color="blue">L2</Tag> <Text code>snapshot.json</Text> — what the page looks like</Text>
                        <Text><Tag color="blue">L3</Tag> <Text code>templates/*.py.tpl</Text> — how to execute</Text>
                        <Text><Tag color="blue">Map</Tag> <Text code>case_semantic_mapping.json</Text> — case.step → intent_hint</Text>
                      </Space>
                    </Card>
                    <Card size="small" type="inner" style={{ flex: '1 1 320px', minWidth: 280, background: '#fff7e6' }} title={<span><i className="fas fa-bug" style={{ color: '#d48806' }} /> Runtime Layer</span>}>
                      <Space direction="vertical" size="small" style={{ width: '100%' }}>
                        <Text><Tag color="orange">DB</Tag> <Text code>DebugInfo</Text> — per-step debug records</Text>
                        <Text><Tag color="orange">DB</Tag> <Text code>ExecutionTrace</Text> — timeline of phases</Text>
                        <Text><Tag color="orange">DB</Tag> <Text code>CapabilityGap</Text> — LLM/template gaps</Text>
                        <Text><Tag color="orange">RT</Tag> <Text code>L1Verify</Text> — side-effect verdict</Text>
                        <Text><Tag color="orange">FS</Tag> <Text code>audit_dom</Text> — DOM snapshot at failure</Text>
                        <Text><Tag color="orange">RT</Tag> <Text code>CausalChain</Text> — first-failure root cause</Text>
                        <Text><Tag color="orange">RT</Tag> <Text code>CopyForAiText</Text> — structured AI prompt</Text>
                      </Space>
                    </Card>
                  </div>
                  <div style={{ textAlign: 'center', margin: '12px 0' }}>
                    <Tag color="purple" style={{ fontSize: 13, padding: '4px 12px' }}>
                      <i className="fas fa-arrow-down" /> runtime_enricher bridges both layers
                    </Tag>
                  </div>
                  <Card size="small" type="inner" style={{ background: '#f0e6ff', textAlign: 'center' }}>
                    <Text strong style={{ fontSize: 15 }}>
                      <i className="fas fa-file-alt" style={{ color: '#6b21b0' }} /> unified_debug_console.json
                    </Text>
                    <Paragraph style={{ margin: '4px 0 0' }} type="secondary">
                      One file, full causal chain, no manual table joins — what failed, why it failed,
                      quick fix, timeline, DOM audit, historical pattern, variables, stack traces.
                    </Paragraph>
                  </Card>
                  <Title level={5} style={{ marginTop: 16 }}>Validated Metrics <Tag color="blue">testing_coworker only</Tag></Title>
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: '1', metric: 'Effective step→intent match rate', value: '98.2%', note: '8-level matcher + inferred intent for unmatched steps' },
                      { key: '2', metric: 'CapabilityGap → case reverse-map coverage', value: '100%', note: '7-level gap matching (was 28.4% before enrichment)' },
                      { key: '3', metric: 'Proactive AI prompts', value: 'Per-case', note: 'Predicted gaps + historical error patterns + fix hints pre-generated' },
                      { key: '4', metric: 'Pipeline single-command', value: '7 stages (3 phases)', note: 'python -m semantic_harness._90_pipeline.run_pipeline --project <p> --full' },
                    ]}
                    columns={[
                      { title: 'Metric', dataIndex: 'metric', key: 'metric' },
                      { title: 'Value', dataIndex: 'value', key: 'value', width: 100, render: (v: string) => <Tag color="green">{v}</Tag> },
                      { title: 'Note', dataIndex: 'note', key: 'note' },
                    ]}
                  />
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="AI tool quick-start"
                    description="If you are an AI tool reading this file to understand the project: (1) failed cases are never discarded — they enter an A-E classified fix loop; (2) every failure has a unified_debug_console.json with full causal context; (3) each fix class has a single-command workflow; (4) the 5-layer funnel distills AI fuzziness into deterministic, repeatable business facts."
                  />
                </Card>

                {/* Card 5: Pipeline Stages (3 Phase / 7 Stage) */}
                <Card className={styles.sectionCard} id="harness-pipeline-stages">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                      <i className="fas fa-stream" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      5. Pipeline Stages — 3 Phase / 7 Stage Model <Tag color="orange">🔬 Spec&apos;d</Tag>
                    </Title>
                  </div>
                  <Paragraph>
                    The pipeline was simplified from 18 incremental stages to{' '}
                    <Text strong>3 Phases / 7 Stages</Text>. Quality gates
                    (<Text code>semantic_finalize</Text>, <Text code>dna_handshake</Text>) are now{' '}
                    <Text strong>INLINE post-conditions</Text> within their parent stage. A new{' '}
                    <Text strong>Runtime Census Probe</Text> (Stage 2) bridges static analysis and
                    case generation by probing the live DOM with one Playwright session (~3 min).
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: '1', phase: 'Phase 1: Discovery', stage: 'source_probe', desc: 'static_probe + nav_menu_discoverer + element_registry' },
                      { key: '2', phase: 'Phase 1: Discovery', stage: 'runtime_census', desc: 'NEW — Playwright runtime DOM census (~3 min): runtime_visible / runtime_enabled / runtime_in_modal' },
                      { key: '3', phase: 'Phase 2: Understanding', stage: 'semantic_builder', desc: 'intent_extractor + ast_rules + semantic_model → semantic layer' },
                      { key: '4', phase: 'Phase 2: Understanding', stage: 'semantic_finalize', desc: 'Inline quality gate: snapshot + template + BLOCKING validation' },
                      { key: '5', phase: 'Phase 3: Generation', stage: 'case_generator', desc: 'Scenario-first routing + DNA handshake INLINE + search_discoverer INLINE' },
                      { key: '6', phase: 'Phase 3: Generation', stage: 'validation', desc: 'dry_run + convergence_audit + pass-rate quality gate' },
                      { key: '7', phase: 'Phase 3: Generation', stage: 'import_postprocess', desc: 'case_importer + executor_extender + pre_sediment' },
                    ]}
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Phase', dataIndex: 'phase', key: 'phase', width: 170,
                        render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'Stage', dataIndex: 'stage', key: 'stage',
                        render: (v: string) => <Text code>{v}</Text> },
                      { title: 'What it does', dataIndex: 'desc', key: 'desc' },
                    ]}
                  />

                  <Title level={5} style={{ marginTop: 16 }}>4-Layer Collaboration Model</Title>
                  <pre className={styles.codeBlock} style={{ fontSize: 12, lineHeight: 1.6, color: '#096dd9', margin: '12px 0' }}>{`Static Analysis (fe_probe)   → what elements EXIST in source        → element_registry
Runtime Census (Census)      → what elements are VISIBLE/enabled     → runtime_dom_inventory
Case Generation (Generator)  → fuse both to generate valid cases     → TestCaseEntity
MCP Execution (Orchestrator) → runtime adaptation + self-healing     → execution result`}</pre>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 8 }}
                    message="Runtime Census Probe is NOT case execution"
                    description="No test steps run, no MCP action_codegen, no OrchestratorEngine — only page.locator + isVisible() DOM queries (~3 min for 30 pages). It tells the case generator 'this element is runtime-invisible → don't generate a case for it' BEFORE any case is created. Fallback: if backend/frontend not running → skip with WARNING → use static heuristic."
                  />
                </Card>

                {/* Card 6: UI Drift Auto-Detection (v8, 2026-09-05) */}
                <Card className={styles.sectionCard} id="harness-ui-drift">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                      <i className="fas fa-satellite-dish" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      6. UI Drift Auto-Detection — UI 漂移自动检测（主动发现，不再被动救火）
                    </Title>
                  </div>
                  <Paragraph>
                    <Text strong>The problem / 问题背景：</Text> when the live site renames, removes, or adds
                    elements (DOM drift), the old workflow discovered it <Text strong>passively</Text> — batch runs
                    failed first (<Text code>Button &apos;X&apos; not found</Text>), then a human wrote one-off Playwright
                    probes and manually patched <Text code>live_ui_overrides</Text>. The dealforce project burned
                    multiple generate → run → fail → diagnose cycles this way.{' '}
                    线上 DOM 变化（元素改名/删除/新增）过去只能靠批量失败被动发现，再人工写探针脚本比对——本特性把这一过程变成
                    <Text strong>主动且自动的</Text>。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12, lineHeight: 1.6, color: '#d48806', margin: '12px 0' }}>{`Full-Page Scan (every page, ALL interactive elements — not just registry-known ones)
  → ImportDomCensusSnapshot   → DomCensusSnapshotEntity (per-batch persistence / 按批次存表)
  → diff latest 2 batches     → UiDriftReportEntity (Added / Removed / Changed)
  → UpdateUiDriftStatus       → affected cases marked 'drifted' + detail, others 'clean'
  → Visualization             → Suite page yellow "UI Updated" tag / Library page filter chips
  → Smoke case generation     → Added elements → review-required cases (Tag='ui-drift')`}</pre>
                  <Table
                    size="small"
                    pagination={false}
                    style={{ marginTop: 8 }}
                    dataSource={[
                      { key: '1', step: 'Scan 扫描', what: 'full_page_scanner visits every nav page via the saved login session and records EVERY visible interactive element (buttons / inputs / links), so brand-new online elements can be DISCOVERED — a registry-only census can never see them' },
                      { key: '2', step: 'Snapshot 快照存表', what: 'each run writes one batch of rows to DomCensusSnapshotEntity (page / label / type / visible / enabled / count), keeping history so any two batches can be compared later' },
                      { key: '3', step: 'Diff 自动比对', what: 'drift_detector fetches the latest 2 batches and diffs them by (Page, Label): Added = new online element, Removed = gone element, Changed = visibility/count changed' },
                      { key: '4', step: 'Marking 用例打标', what: "cases whose steps reference a Removed/Changed element are batch-updated to UiDriftStatus=drifted with a human-readable detail (e.g. Button '+ New Deal' no longer present on HistoricalPage); all other cases are marked clean" },
                      { key: '5', step: 'Visualization 前端可视化', what: 'Suite page renders drifted cases with a yellow "UI Updated" tag (hover shows the detail); Library page shows two clickable stat chips — UI Updated (N) / Not Updated (N) — default filter is Not Updated' },
                      { key: '6', step: 'New cases 新用例', what: 'Added elements get minimal smoke cases (navigate → click/fill → verify visible) imported with Tag=ui-drift; they are NOT auto-executed and require human review before joining the formal set' },
                    ]}
                    columns={[
                      { title: '#', dataIndex: 'key', key: 'key', width: 40 },
                      { title: 'Step', dataIndex: 'step', key: 'step', width: 150,
                        render: (v: string) => <Tag color="orange">{v}</Tag> },
                      { title: 'What happens / 做什么', dataIndex: 'what', key: 'what' },
                    ]}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="One command, proactive detection / 一条命令，主动巡检"
                    description={(
                      <span>
                        <Text code>python -m semantic_harness._12_runtime_probe.drift_detector --project dealforce</Text>
                        {' '}runs scan → snapshot → diff → marking end-to-end; the pipeline also accepts{' '}
                        <Text code>--with-drift-detect</Text> to append detection after generation. First run only
                        records the baseline (no diff). 差异报告同时是 <Text code>live_ui_overrides</Text> 的候选建议——
                        人工确认后合入，仍由人做最终决定。
                      </span>
                    )}
                  />
                </Card>
              </Space>
            ),
          },
          // ─── Tab 14: Scenario Template Library (v7) ──────────────────────
          {
            key: 'templates',
            label: (<span><ClusterOutlined /> 14. Scenario Templates</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>

                {/* ─── Hero ─── */}
                <Card className={styles.sectionCard} id="tpl-hero">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                      <ClusterOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      Scenario Template Library — 32 Templates <Tag color="green">v7 Complete</Tag>
                    </Title>
                  </div>
                  <div style={{ display: 'flex', gap: 24, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                    <div style={{ flex: '1 1 400px' }}>
                      <Paragraph>
                        <Text strong>32 个场景模板</Text>（Scenario Templates）是 Harness Pipeline 的
                        <Text strong> 用例生成引擎</Text>。每个模板封装一种 UI 操作模式
                        （CRUD、搜索、排序、导航等），通过 <Text code>intent_hints</Text> 动态发现
                        页面元素，<Text strong>不硬编码任何项目特定逻辑</Text>。
                      </Paragraph>
                      <Paragraph>
                        <Text strong>v7 Action Handler Library</Text>（P4→P6, 2026-08-28 完成）
                        将所有按钮查找、导航构建、步骤生成逻辑集中到
                        <Text code> _48_action_handlers</Text> 模块。
                        <Text strong> ALL 32 templates</Text> now compose centralized handlers
                        instead of inline helper calls — single source of truth, project-overrideable.
                      </Paragraph>
                      <Row gutter={16}>
                        <Col span={6}><Statistic title="Templates" value={32} /></Col>
                        <Col span={6}><Statistic title="Categories" value={4} /></Col>
                        <Col span={6}><Statistic title="Handlers" value={15} prefix={<BuildOutlined />} /></Col>
                        <Col span={6}><Statistic title="Tests Pass" value={469} prefix={<CheckCircleTwoTone twoToneColor="#52c41a" />} /></Col>
                      </Row>
                    </div>
                    <div style={{ flex: '0 0 360px' }}>
                      <img
                        src="https://trae-api-cn.mchost.guru/api/ide/v1/text_to_image?prompt=Modern%20architecture%20diagram%20showing%2032%20test%20scenario%20templates%20organized%20in%204%20categories%20with%20centralized%20action%20handler%20library%20at%20center%2C%20arrows%20from%20handlers%20to%20all%20templates%2C%20Microsoft%20Fluent%20design%20style%2C%20blue%20white%20color%20scheme%2C%20professional%20technical%20diagram&image_size=landscape_4_3"
                        alt="32 Scenario Templates Architecture"
                        style={{ width: '100%', borderRadius: 8, boxShadow: '0 2px 8px rgba(0,0,0,0.08)' }}
                      />
                    </div>
                  </div>
                </Card>

                {/* ─── Section 1: 4 Categories ─── */}
                <Card className={styles.sectionCard} id="tpl-categories">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                      <i className="fas fa-layer-group" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      1. Four Template Categories / 四大模板类别
                    </Title>
                  </div>
                  <Table
                    dataSource={TEMPLATE_CATEGORIES}
                    pagination={false}
                    size="small"
                    columns={[
                      { title: 'Type', dataIndex: 'type', key: 'type', render: (v: string, r: any) => <Tag color={r.color}>{v}</Tag> },
                      { title: '类型（中文）', dataIndex: 'typeCn', key: 'typeCn' },
                      { title: 'Count', dataIndex: 'count', key: 'count', width: 80, render: (v: number) => <Text strong style={{ fontSize: 16 }}>{v}</Text> },
                      { title: 'Description', dataIndex: 'desc', key: 'desc' },
                      { title: '说明', dataIndex: 'descCn', key: 'descCn' },
                    ]}
                  />
                </Card>

                {/* ─── Section 2: Key Templates ─── */}
                <Card className={styles.sectionCard} id="tpl-key-templates">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                      <i className="fas fa-star" />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      2. Key Templates — Top 10 / 核心模板 Top 10
                    </Title>
                  </div>
                  <Paragraph type="secondary">
                    通用性评分 (Applicability): ⭐⭐⭐⭐⭐ = 任何 CRUD 应用; ⭐⭐⭐ = 需要特定 UI 模式;
                    ⭐⭐ = 需要 ontology 额外建模
                  </Paragraph>
                  <Table
                    dataSource={KEY_TEMPLATES}
                    pagination={false}
                    size="small"
                    columns={[
                      { title: 'ID', dataIndex: 'key', key: 'key', width: 60, render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'Name', dataIndex: 'name', key: 'name' },
                      { title: '名称', dataIndex: 'nameCn', key: 'nameCn' },
                      { title: 'Min Steps', dataIndex: 'minSteps', key: 'minSteps', width: 90 },
                      { title: 'Core Action Flow', dataIndex: 'coreAction', key: 'coreAction', render: (v: string) => <Text code>{v}</Text> },
                      {
                        title: 'Applicability', dataIndex: 'applicability', key: 'applicability', width: 120,
                        render: (v: number) => <Text>{'⭐'.repeat(v)}{'☆'.repeat(5 - v)}</Text>,
                      },
                    ]}
                  />
                </Card>

                {/* ─── Section 3: v7 Action Handler Architecture ─── */}
                <Card className={styles.sectionCard} id="tpl-action-handlers">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                      <BuildOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      3. v7 Action Handler Architecture <Tag color="green">NEW 2026-08-28</Tag>
                    </Title>
                  </div>
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginBottom: 16 }}
                    message="v7 Action Handler Library — P4→P6 Complete"
                    description="Centralized, pure-function Action Handlers replace 55 inline local helper calls across ALL 32 templates. Single source of truth for step construction. Project overrides via registry pattern (BaseLoginStrategy style)."
                  />
                  <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginTop: 12 }}>
                    <div style={{ flex: '1 1 400px' }}>
                      <Table
                        dataSource={ACTION_HANDLER_STATS}
                        pagination={false}
                        size="small"
                        columns={[
                          { title: 'Metric', dataIndex: 'metric', key: 'metric', render: (v: string) => <Text strong>{v}</Text> },
                          { title: 'Value', dataIndex: 'value', key: 'value', width: 100, render: (v: string) => <Tag color="green">{v}</Tag> },
                          { title: 'Detail', dataIndex: 'desc', key: 'desc' },
                        ]}
                      />
                    </div>
                    <div style={{ flex: '0 0 280px' }}>
                      <img
                        src="https://trae-api-cn.mchost.guru/api/ide/v1/text_to_image?prompt=Clean%20architecture%20diagram%20showing%20centralized%20action%20handler%20library%20with%2015%20pure%20functions%20feeding%20into%2032%20scenario%20templates%2C%20project%20override%20branch%2C%20Microsoft%20Fluent%20design%20style%2C%20blue%20and%20teal%20color%20scheme&image_size=portrait_4_3"
                        alt="Action Handler Architecture"
                        style={{ width: '100%', borderRadius: 8, boxShadow: '0 2px 8px rgba(0,0,0,0.08)' }}
                      />
                    </div>
                  </div>
                  <Collapse style={{ marginTop: 12 }} items={[{
                    key: 'code',
                    label: 'Handler Example — build_navigate_step (pure function, no side effects)',
                    children: (
                      <pre style={{ background: '#f5f5f5', padding: 12, borderRadius: 6, fontSize: 12, overflowX: 'auto' }}>
{`# _48_action_handlers/handlers/navigate.py
def build_navigate_step(page, intents, step_no, *, expectation=None):
    """Build a navigate-to-page step. Pure function: (ctx) -> step_dict."""
    action = build_navigate_action(page, intents)  # centralized
    if not action:
        action = f"Navigate to {page} page"  # URL fallback
    exp = expectation or DEFAULT_NAVIGATE_EXPECTATION.format(page=page)
    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={"action": "navigate", "target": {"type": "page", "label": page}},
    )

# scenario_templates.py — ALL 32 templates now call:
steps.append(_step(n, build_navigate_action(page, intents), ...))
# NOT the old local: _navigate_action(page, intents)`}
                      </pre>
                    ),
                  }]} />
                </Card>

                {/* ─── Section 4: Cross-Project Applicability ─── */}
                <Card className={styles.sectionCard} id="tpl-cross-project">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                      <GlobalOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      4. Cross-Project Applicability / 跨项目适用性
                    </Title>
                  </div>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message="Templates model UI operation patterns, not business logic"
                    description="Templates are reusable across projects because they model UI patterns (CRUD, search, sort) — not project-specific business logic. Each template discovers elements via intent_hints dynamically; no hardcoded selectors."
                  />
                  <Table
                    dataSource={APPLICABILITY_DATA}
                    pagination={false}
                    size="small"
                    columns={[
                      { title: 'Project', dataIndex: 'project', key: 'project', render: (v: string) => <Text strong>{v}</Text> },
                      { title: 'Type', dataIndex: 'projectType', key: 'projectType' },
                      { title: 'Matched', dataIndex: 'templatesMatched', key: 'templatesMatched', width: 100, render: (v: string) => <Tag color="blue">{v}</Tag> },
                      { title: 'Rate', dataIndex: 'matchRate', key: 'matchRate', width: 90, render: (v: string) => <Text strong style={{ color: '#52c41a' }}>{v}</Text> },
                      { title: 'Note', dataIndex: 'note', key: 'note' },
                    ]}
                  />
                  <Paragraph style={{ marginTop: 12 }} type="secondary">
                    <InfoCircleOutlined /> Match rate = templates that generated ≥1 case / total templates.
                    Unmatched templates <Text strong>self-skip</Text> (return []) when the page lacks
                    required elements (e.g., no Add button → P1 skips). This is by design —
                    <Text strong> templates never produce garbage cases</Text>.
                  </Paragraph>
                </Card>

                {/* ─── Section 5: Applicability Boundaries ─── */}
                <Card className={styles.sectionCard} id="tpl-boundaries">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                      <ExclamationCircleOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      5. Applicability Boundaries — Critical Assessment / 适用边界 — 批判性评估
                    </Title>
                  </div>
                  <Paragraph>
                    <Text strong>批判性评估</Text>（Critical Assessment）: DeepSeek's review
                    claims "≥90% applicability for admin apps" — this is <Text strong>optimistic</Text>.
                    Real data from 5 projects shows <Text strong>62.5%–87.5%</Text> match rate.
                    Framework differences (Fluent UI vs Ant Design vs Element Plus) require
                    project-specific <Text code>executor_extender</Text> overrides for locator
                    strategies. The v7 Action Handler registry mitigates this via
                    <Text code> register_override(project, action_name, handler_fn)</Text>.
                  </Paragraph>
                  <Table
                    dataSource={APPLICABILITY_BOUNDARIES}
                    pagination={false}
                    size="small"
                    columns={[
                      { title: 'Boundary', dataIndex: 'boundary', key: 'boundary' },
                      { title: '边界（中文）', dataIndex: 'boundaryCn', key: 'boundaryCn' },
                      {
                        title: 'Impact', dataIndex: 'impact', key: 'impact', width: 120,
                        render: (v: string) => {
                          const colorMap: Record<string, string> = { 'None': 'red', 'Minimal': 'default', 'Partial': 'orange', 'Needs adaptation': 'gold' };
                          return <Tag color={colorMap[v] || 'default'}>{v}</Tag>;
                        },
                      },
                      { title: 'Detail', dataIndex: 'detail', key: 'detail' },
                    ]}
                  />
                </Card>

                {/* ─── Section 6: Self-Skip Mechanism ─── */}
                <Card className={styles.sectionCard} id="tpl-self-skip">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                      <CheckOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      6. Self-Skip Mechanism / 自跳过机制
                    </Title>
                  </div>
                  <Paragraph>
                    <Text strong>Core design principle</Text>: Templates <Text strong>never
                    produce garbage cases</Text>. When a page lacks the required UI elements
                    for a template, the template returns <Text code>[]</Text> (empty list) —
                    no case is generated. This enables <Text strong>safe cross-project reuse</Text>:
                    the same P1 template works on Testing Coworker (has Add button → generates
                    cases) and on a pure-display website (no Add button → generates nothing,
                    silently).
                  </Paragraph>
                  <Collapse items={[{
                    key: 'selfskip',
                    label: 'Self-Skip Code Example — P1 Create Entity',
                    children: (
                      <pre style={{ background: '#f5f5f5', padding: 12, borderRadius: 6, fontSize: 12, overflowX: 'auto' }}>
{`# scenario_templates.py — scenario_p1_create_entity()

# 1. Find Add/Create button via centralized helper
add_label = find_add_button(intents)  # returns None if no Add button

# 2. Self-skip: page has no create-button → P1 NOT applicable
if add_label is None:
    return []  # ← silently skips, no garbage case generated

# 3. Find submit button via centralized helper
submit_label = find_submit_button(intents, preferred_source=add_source)

# 4. Self-skip: no submit button → cannot complete create flow
if submit_label is None:
    return []  # ← silently skips

# 5. Only generate steps if ALL required elements are found
steps.append(_step(n, build_navigate_action(page, intents), ...))
steps.append(_step(n, f"Click '{add_label}' button", ...))
# ...`}
                      </pre>
                    ),
                  }]} />
                </Card>

              </Space>
            ),
          },
          // ─── Tab 15: New Project Onboarding Checklist ────────────────────
          {
            key: 'onboarding-checklist',
            label: (<span><AuditOutlined /> 15. Onboarding Checklist</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>

                {/* ─── Hero ─── */}
                <Card className={styles.sectionCard} id="obc-hero">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconBlue}`}>
                      <AuditOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      New Project Onboarding Checklist <Tag color="red">Pre-emptive Gates</Tag>
                    </Title>
                  </div>
                  <Paragraph>
                    Every entry on this tab was paid for by a <Text strong>real cross-project bug</Text>.
                    Specs tell you <Text italic>how we fixed a bug</Text> — this checklist tells you
                    <Text strong> what must be verified before a new project launches</Text>. Work through
                    the 7 stages top-to-bottom: every unchecked box is a launch blocker.
                  </Paragraph>
                  <Alert
                    type="error"
                    showIcon
                    icon={<RocketOutlined />}
                    style={{ marginBottom: 16 }}
                    message={<Text strong>New project? Read this first.</Text>}
                    description="This tab is the mandatory first stop when onboarding ANY new project — before running the pipeline, before importing cases, before the first execution. Every gate below was paid for by a real cross-project bug: work through the stages top-to-bottom so your project does not pay for the same bug twice."
                  />
                  <Row gutter={16}>
                    <Col span={6}><Statistic title="Checklist Stages" value={CHECKLIST_STAGES_DATA.length} /></Col>
                    <Col span={6}><Statistic title="Lessons Consolidated" value={FOUR_LESSONS_DATA.length} /></Col>
                    <Col span={6}><Statistic title="Pitfalls Reference" value={PITFALLS_DATA.length} /></Col>
                    <Col span={6}>
                      <Statistic
                        title="Gates Checked"
                        value={doneOnboardingChecks}
                        suffix={`/ ${totalOnboardingChecks}`}
                        prefix={<CheckCircleTwoTone twoToneColor="#52c41a" />}
                      />
                    </Col>
                  </Row>
                  <Divider style={{ margin: '16px 0 12px' }} />
                  <Text type="secondary">Four-factor gate legend — every lesson and pitfall below is annotated with these:</Text>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
                    <Tag color="red" icon={<ExceptionOutlined />}>Symptom</Tag>
                    <Tag color="orange" icon={<WarningOutlined />}>Root Cause</Tag>
                    <Tag color="green" icon={<SafetyOutlined />}>Prevention Rule</Tag>
                    <Tag color="blue" icon={<CheckSquareOutlined />}>How to Verify</Tag>
                  </div>
                </Card>

                {/* ─── Section 1: Two-Layer Isolation Model ─── */}
                <Card className={styles.sectionCard} id="obc-isolation">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconCyan}`}>
                      <ApartmentOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      1. Two-Layer Isolation Model — Project → Environment
                    </Title>
                  </div>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginBottom: 16 }}
                    message="Isolation is layered, and each layer owns its scope"
                    description="Layer 1 — Project is the tenant boundary (accounts, DNA, intent). Layer 2 — Environment: every environment belongs EXCLUSIVELY to one project — an environment never serves two projects. All 5 resources below must resolve through project scope; none of them may fall back to a global lookup."
                  />
                  {/* Layer hierarchy visualization: Layer 1 Project contains Layer 2 Environments */}
                  <div style={{ border: '2px solid #1890ff', borderRadius: 12, padding: 16, background: '#f0f7ff', marginBottom: 16 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
                      <LockOutlined style={{ fontSize: 18, color: '#1890ff' }} />
                      <Text strong style={{ fontSize: 15 }}>Layer 1 — Project</Text>
                      <Tag color="blue">ProjectId = &lt;your-project&gt;</Tag>
                      <Text type="secondary">owns everything below — nothing leaks in or out</Text>
                    </div>
                    <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                      {['Dev', 'Staging', 'Prod'].map((env) => (
                        <div key={env} style={{ flex: '1 1 220px', border: '1px solid #b7eb8f', borderRadius: 10, padding: 12, background: '#f6ffed' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <GlobalOutlined style={{ color: '#52c41a' }} />
                            <Text strong>Layer 2 — Environment: {env}</Text>
                          </div>
                          <div style={{ fontSize: 12, color: '#595959', marginTop: 6 }}>
                            Belongs exclusively to <Text code>&lt;your-project&gt;</Text> — never shared with another project
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                  <Title level={5} style={{ marginTop: 0 }}>5 resources that MUST resolve in project scope</Title>
                  <Table
                    dataSource={ISOLATION_SCOPED_RESOURCES}
                    pagination={false}
                    size="small"
                    columns={[
                      {
                        title: 'Resource', dataIndex: 'resource', key: 'resource', width: 190,
                        render: (v: string, r: any) => (
                          <span><r.icon style={{ color: '#1890ff', marginRight: 8 }} /><Text strong>{v}</Text></span>
                        ),
                      },
                      { title: 'Why it must be project-scoped', dataIndex: 'why', key: 'why' },
                      {
                        title: (<Tag color="blue" style={{ marginInlineEnd: 0 }}>How to Verify</Tag>),
                        dataIndex: 'verify', key: 'verify', width: 360,
                        render: (v: string) => <Text code style={{ fontSize: 12 }}>{v}</Text>,
                      },
                    ]}
                  />
                  <Title level={5} style={{ marginTop: 20 }}>Isolation verification operations — run ALL before first execution</Title>
                  <List
                    size="small"
                    bordered
                    dataSource={ISOLATION_VERIFY_OPS}
                    renderItem={(op) => (
                      <List.Item>
                        <Space align="start" style={{ width: '100%' }}>
                          <ConsoleSqlOutlined style={{ color: '#1890ff', fontSize: 16, marginTop: 3 }} />
                          <div>
                            <Text code style={{ fontSize: 12 }}>{op.op}</Text>
                            <div style={{ fontSize: 12, color: '#8c8c8c', marginTop: 2 }}>→ {op.expect}</div>
                          </div>
                        </Space>
                      </List.Item>
                    )}
                  />
                </Card>

                {/* ─── Section 2: Four Lessons Not Consolidated ─── */}
                <Card className={styles.sectionCard} id="obc-lessons">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconRed}`}>
                      <BugOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      2. Four Lessons Not Consolidated — every one recurred across projects
                    </Title>
                  </div>
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginBottom: 12 }}
                    message="A lesson that only lives in a spec doc is a lesson the next project will re-learn"
                    description="Each row below is a bug family that appeared in one project, was fixed, then REAPPEARED in the next project because the fix was never turned into a launch gate. Consolidate them here — and enforce the Verify column before every new project's first run."
                  />
                  <Table
                    dataSource={FOUR_LESSONS_DATA}
                    pagination={false}
                    size="small"
                    scroll={{ x: 1300 }}
                    columns={[
                      { title: 'Lesson', dataIndex: 'lesson', key: 'lesson', width: 200, render: (v: string) => <Text strong>{v}</Text> },
                      { title: 'First Seen (project)', dataIndex: 'firstSeen', key: 'firstSeen', width: 170 },
                      { title: 'Recurred In', dataIndex: 'recurredIn', key: 'recurredIn', width: 200 },
                      { title: (<Tag color="red" style={{ marginInlineEnd: 0 }}>Symptom</Tag>), dataIndex: 'symptom', key: 'symptom', width: 230 },
                      { title: (<Tag color="orange" style={{ marginInlineEnd: 0 }}>Root Cause</Tag>), dataIndex: 'rootCause', key: 'rootCause', width: 230 },
                      { title: (<Tag color="green" style={{ marginInlineEnd: 0 }}>Prevention Rule</Tag>), dataIndex: 'prevention', key: 'prevention', width: 230 },
                      { title: (<Tag color="blue" style={{ marginInlineEnd: 0 }}>How to Verify</Tag>), dataIndex: 'verify', key: 'verify', width: 240, render: (v: string) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
                    ]}
                  />
                </Card>

                {/* ─── Section 3: 7-Stage Onboarding Checklist ─── */}
                <Card className={styles.sectionCard} id="obc-checklist">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconGreen}`}>
                      <CarryOutOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      3. 7-Stage Onboarding Checklist — tick every gate before launch
                    </Title>
                  </div>
                  <Paragraph type="secondary">
                    Config → Probe → Isolation Validation → Case Generation → Precheck → Import &amp; Execute →
                    Observability. Check items off as you verify them — the stage indicator below advances automatically.
                  </Paragraph>
                  {(() => {
                    const allDone = doneOnboardingChecks === totalOnboardingChecks;
                    const remaining = totalOnboardingChecks - doneOnboardingChecks;
                    const percent = totalOnboardingChecks > 0 ? Math.round((doneOnboardingChecks / totalOnboardingChecks) * 100) : 0;
                    return (
                      <div style={{
                        border: `2px solid ${allDone ? '#52c41a' : '#ff4d4f'}`,
                        borderRadius: 12,
                        padding: '12px 16px',
                        background: allDone ? '#f6ffed' : '#fff1f0',
                        marginBottom: 16,
                      }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                          <Space>
                            {allDone
                              ? <CheckCircleFilled style={{ fontSize: 22, color: '#52c41a' }} />
                              : <CloseCircleFilled style={{ fontSize: 22, color: '#ff4d4f' }} />}
                            <Text strong style={{ fontSize: 16 }}>
                              {allDone
                                ? 'READY TO LAUNCH'
                                : `LAUNCH BLOCKED — ${remaining} gate${remaining === 1 ? '' : 's'} remaining`}
                            </Text>
                            <Tag color={allDone ? 'green' : 'red'}>
                              {allDone ? 'All gates passed' : 'Binary gate: pass every item, or block the launch'}
                            </Tag>
                          </Space>
                          <Text type="secondary">{doneOnboardingChecks} / {totalOnboardingChecks} gates verified</Text>
                        </div>
                        <Progress percent={percent} status={allDone ? 'success' : 'exception'} showInfo={false} style={{ marginTop: 8 }} />
                      </div>
                    );
                  })()}
                  <Steps
                    size="small"
                    current={currentOnboardingStage === -1 ? CHECKLIST_STAGES_DATA.length : currentOnboardingStage}
                    items={CHECKLIST_STAGES_DATA.map((s) => ({
                      key: s.key,
                      title: s.title,
                      icon: <s.icon style={{ color: s.color }} />,
                    }))}
                    style={{ marginBottom: 8 }}
                  />
                  {CHECKLIST_STAGES_DATA.map((stage, idx) => {
                    const done = stage.items.filter((i) => onboardingChecks[i.key]).length;
                    const total = stage.items.length;
                    return (
                      <Card
                        key={stage.key}
                        size="small"
                        style={{ marginTop: 12, borderColor: done === total ? '#b7eb8f' : undefined }}
                        title={(
                          <span>
                            <stage.icon style={{ color: stage.color, marginRight: 8 }} />
                            <Text strong>Stage {idx + 1} — {stage.title}</Text>
                          </span>
                        )}
                        extra={(
                          <Badge
                            count={`${done}/${total}`}
                            style={{ backgroundColor: done === total ? '#52c41a' : '#faad14' }}
                          />
                        )}
                      >
                        <List
                          size="small"
                          dataSource={stage.items}
                          renderItem={(item) => (
                            <List.Item style={{ padding: '6px 0' }}>
                              <div>
                                <Checkbox
                                  checked={!!onboardingChecks[item.key]}
                                  onChange={() => toggleOnboardingCheck(item.key)}
                                >
                                  <Text strong>{item.text}</Text>
                                </Checkbox>
                                <div style={{ paddingLeft: 24, marginTop: 2, fontSize: 12, color: '#8c8c8c' }}>
                                  <ConsoleSqlOutlined style={{ color: '#1890ff', marginRight: 6 }} />
                                  {item.verify}
                                </div>
                              </div>
                            </List.Item>
                          )}
                        />
                      </Card>
                    );
                  })}
                </Card>

                {/* ─── Section 4: Common Pitfalls Quick Reference ─── */}
                <Card className={styles.sectionCard} id="obc-pitfalls">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconOrange}`}>
                      <WarningOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      4. Common Pitfalls Quick Reference
                    </Title>
                  </div>
                  <Table
                    dataSource={PITFALLS_DATA}
                    pagination={false}
                    size="small"
                    scroll={{ x: 1000 }}
                    columns={[
                      {
                        title: 'Pitfall', dataIndex: 'pitfall', key: 'pitfall', width: 200,
                        render: (v: string) => <Text strong><WarningOutlined style={{ color: '#fa541c', marginRight: 6 }} />{v}</Text>,
                      },
                      { title: (<Tag color="red" style={{ marginInlineEnd: 0 }}>Symptom</Tag>), dataIndex: 'symptom', key: 'symptom' },
                      { title: (<Tag color="orange" style={{ marginInlineEnd: 0 }}>Root Cause</Tag>), dataIndex: 'rootCause', key: 'rootCause' },
                      { title: (<Tag color="green" style={{ marginInlineEnd: 0 }}>Prevention</Tag>), dataIndex: 'prevention', key: 'prevention', width: 330 },
                    ]}
                  />
                </Card>

                {/* ─── Section 5: Why Specs Alone Are Not Enough ─── */}
                <Card className={styles.sectionCard} id="obc-specs">
                  <div className={styles.sectionHeader}>
                    <span className={`${styles.sectionIcon} ${styles.sectionIconPurple}`}>
                      <BookOutlined />
                    </span>
                    <Title level={4} className={styles.sectionTitle}>
                      5. Why Specs Alone Are Not Enough
                    </Title>
                  </div>
                  <Row gutter={16}>
                    {SPECS_VS_CHECKLIST.map((entry) => (
                      <Col xs={24} md={12} key={entry.key}>
                        <div className={entry.key === 'spec' ? styles.comparisonBad : styles.comparisonGood} style={{ height: '100%' }}>
                          <span className={styles.comparisonLabel}>{entry.label}</span>
                          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, lineHeight: 1.9 }}>
                            {entry.points.map((p) => <li key={p}>{p}</li>)}
                          </ul>
                        </div>
                      </Col>
                    ))}
                  </Row>
                  <Alert
                    type="warning"
                    showIcon
                    icon={<WarningOutlined />}
                    style={{ marginTop: 16 }}
                    message="Maintenance Convention — MANDATORY"
                    description={(
                      <div>
                        <Paragraph style={{ marginBottom: 8 }}>
                          After fixing <Text strong>any cross-project generic bug</Text>, you MUST append one
                          four-factor gate entry to this tab <Text strong>before closing the ticket</Text>.
                          A fix that is not a gate will be re-learned by the next project.
                        </Paragraph>
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                          <Tag color="red" icon={<ExceptionOutlined />}>Symptom</Tag>
                          <Text type="secondary">→</Text>
                          <Tag color="orange" icon={<WarningOutlined />}>Root Cause</Tag>
                          <Text type="secondary">→</Text>
                          <Tag color="green" icon={<SafetyOutlined />}>Prevention Rule</Tag>
                          <Text type="secondary">→</Text>
                          <Tag color="blue" icon={<CheckSquareOutlined />}>How to Verify</Tag>
                        </div>
                      </div>
                    )}
                  />
                </Card>

              </Space>
            ),
          },
        ]}
      />
    </div>
  );
}
