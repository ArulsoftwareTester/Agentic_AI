import { useState } from 'react';
import { Card, Tabs, Typography, Collapse, Space, Alert, Tag, Table } from 'antd';
import {
  AppstoreOutlined,
  BulbOutlined,
  TrophyOutlined,
  SyncOutlined,
  TableOutlined,
  ThunderboltOutlined,
  FireOutlined,
  BookOutlined,
  AimOutlined,
  ExperimentOutlined,
  CompassOutlined,
  DatabaseOutlined,
  CodeOutlined,
  CheckCircleOutlined,
  WarningOutlined,
  CloseCircleOutlined,
} from '@ant-design/icons';
import styles from './index.module.less';

const { Title, Paragraph, Text } = Typography;

/* ============================================================
 * TechShare.tsx —— 内部技术分享 PPT 页面化
 *
 * 标题：从"调试地狱"到"教练带一遍"
 * 副标题：Testing Coworker 语义层架构与步步沉淀方法论
 * 日期：内部技术分享 · 2026-07-09
 *
 * 设计原则（与 HowItWorks.tsx 一致）：
 *  - 每章节先一句话讲核心信息
 *  - 技术细节放 Collapse（默认收起）
 *  - 状态标记：✅已实现 绿色 / ⚠️部分实现 橙色 / ❌未实现 红色
 *  - 断点用 Alert 高亮（type=error/warning）
 *  - 每个说法必须有代码依据，标注文件路径和行号
 *
 * 内容来源说明：
 *  - 第三/四/五部分：用户已验证的 PPT 大纲原文（含代码行号依据）
 *  - 第一/二部分：基于大纲描述构建，沿用 HowItWorks.tsx 既有概念体系
 * ============================================================ */

// ─── 状态标记 Tag 组件 ───────────────────────────────────────────────
function StatusTag({ status }: { status: 'ok' | 'warn' | 'fail' }) {
  if (status === 'ok') {
    return (
      <Tag color="green" icon={<CheckCircleOutlined />}>
        ✅ 已实现
      </Tag>
    );
  }
  if (status === 'warn') {
    return (
      <Tag color="orange" icon={<WarningOutlined />}>
        ⚠️ 部分实现
      </Tag>
    );
  }
  return (
    <Tag color="red" icon={<CloseCircleOutlined />}>
      ❌ 未实现
    </Tag>
  );
}

// ─── Tab 1 概念总览（14 个概念）─────────────────────────────────────
const CONCEPT_OVERVIEW = [
  { key: '1', concept: 'IntentHint', plain: '意图便签', explain: '描述"用户想做什么"的小卡片，跳过 LLM 推断的加速器' },
  { key: '2', concept: 'semantic_snapshot', plain: '语义快照', explain: '一组 selector 集合，告诉系统"元素在页面哪里"' },
  { key: '3', concept: 'ActionCodegen builder', plain: '代码生成器', explain: '把意图转成可执行代码的引擎，无 builder = 这个操作不会做' },
  { key: '4', concept: 'CapabilityGap 表', plain: '能力缺口表', explain: '记录"系统还不会什么"，待开发者补全' },
  { key: '5', concept: 'CapabilityLearned 表', plain: '能力学习表', explain: '记录"系统学会了什么"，执行时直接用' },
  { key: '6', concept: 'recording.gen.yaml', plain: '录制产物', explain: '录制时自动产出，优先级最高（> 手动 > probe）' },
  { key: '7', concept: 'NLConverter', plain: '意图转换器', explain: 'NL → IntentHint，三层兜底 rule→template→LLM' },
  { key: '8', concept: 'Template', plain: '模板', explain: '"怎么做"的操作手册，渲染后调 Playwright API' },
  { key: '9', concept: 'IExecutor Adapter', plain: '执行器适配器', explain: '平台无关接口，click/fill/get_text 等抽象动作' },
  { key: '10', concept: 'CapabilityProbeService', plain: '能力探查器', explain: '录制时主动查 builder + snapshot，发现 gap' },
  { key: '11', concept: 'config_loader', plain: '配置加载器', explain: '三层 deep-merge（recording.gen.yaml > .gen.yaml > .yaml）' },
  { key: '12', concept: '_ACTION_BUILDERS', plain: '动作构建器注册表', explain: '通过 __init_subclass__ 自动填充的 builder dict' },
  { key: '13', concept: 'Playwright', plain: '执行器', explain: 'Web DOM 操作的执行器，渲染后真调 page API' },
  { key: '14', concept: 'fast-path', plain: '快速路径', explain: '命中 CapabilityLearned 即跳过 LLM，~1.5s 完成' },
];

// ─── Tab 1 概念关系图（ASCII）────────────────────────────────────────
const CONCEPT_RELATION_DIAGRAM = `┌─────────────────────────────────────────────────────────────────────┐
│                     概念关系图：从意图到执行                          │
│                                                                     │
│   用户意图（NL）                                                    │
│      │                                                              │
│      ▼                                                              │
│   ┌──────────────┐                                                  │
│   │ IntentHint   │  "用户想做什么"的便签（action + target + context）│
│   │ （意图便签） │                                                  │
│   └──────┬───────┘                                                  │
│          │                                                          │
│          ▼                                                          │
│   ┌──────────────────────┐                                          │
│   │ semantic_snapshot    │  "元素在哪里"的地图（selector 集合）      │
│   │ （语义快照）         │  config_loader 三层 merge 产出            │
│   └──────┬───────────────┘                                          │
│          │                                                          │
│          ▼                                                          │
│   ┌──────────────────────┐                                          │
│   │ 执行指令 sample_code │  ActionCodegen builder 生成（意图→代码）  │
│   │ （sample_code）      │  Template 渲染 __INTENT_JSON__ 占位符     │
│   └──────┬───────────────┘                                          │
│          │                                                          │
│          ▼                                                          │
│   ┌──────────────────────┐                                          │
│   │ IExecutor Adapter    │  平台无关接口 → Playwright/Appium/...    │
│   │ （适配器）           │  click(locator) / fill(locator, value)   │
│   └──────────────────────┘                                          │
│                                                                     │
│   沉淀回流：CapabilityLearned 表记录命中过的 IntentHint + selector   │
│             下次执行查 Learned → fast-path 跳过 LLM（Phase 2 待实现） │
└─────────────────────────────────────────────────────────────────────┘`;

// ─── Tab 2 修复 vs 进化 对比表 ──────────────────────────────────────
const HEAL_VS_EVOLVE_TABLE = [
  { key: '1', dimension: '触发时机', heal: '执行失败时被动触发', evolve: '录制时主动探查 gap' },
  { key: '2', dimension: '学习内容', heal: '修一个 selector', evolve: '沉淀一条能力（4 层）' },
  { key: '3', dimension: '知识留存', heal: '无（一次性修复）', evolve: 'DB + 版本化 YAML' },
  { key: '4', dimension: '复用能力', heal: '不能', evolve: '下次执行 fast-path（Phase 2）' },
  { key: '5', dimension: '系统行为', heal: '更多脚本 = 更脆弱', evolve: '更多运行 = 更智能' },
  { key: '6', dimension: '类比', heal: '做错题才记一道', evolve: '教练讲一遍全记住' },
];

// ─── Tab 2 录制定位 误区 vs 正解 ────────────────────────────────────
const RECORDING_MISCONCEPTION_TABLE = [
  {
    key: '1',
    misconception: '录制产出"裸脚本"，直接执行',
    correct: '录制产出结构化数据（IntentHint + selector + action_pattern），喂给现有执行链路',
    evidence: 'recording_manager.py L247-L262 采集 features；NLConverter 产出 IntentHint 而非脚本',
  },
  {
    key: '2',
    misconception: '录制是一次性的，录完就结束',
    correct: '录制是"步步沉淀"——每一步都让系统学到 4 层东西，越来越聪明',
    evidence: 'CapabilityLearnedWriter + YamlWriter 在每步录制后写入',
  },
  {
    key: '3',
    misconception: '录制替代 case 编写',
    correct: '录制补充 case 执行——录制喂能力，执行用能力',
    evidence: '录制产出 recording.gen.yaml + CapabilityLearned，执行查这两者做 fast-path',
  },
  {
    key: '4',
    misconception: '录制只解决"selector 不对"',
    correct: '录制同时发现 builder 缺口（GapType=3 RecordingDiscovered）',
    evidence: 'capability_probe_service.py L41-L99 主动查 _ACTION_BUILDERS + snapshot',
  },
];

// ─── Tab 3 五个核心环节 流程图（用户原文）──────────────────────────
const FIVE_STAGES_DIAGRAM = `┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  ① 语义定义  │ ─→ │  ② 意图推断  │ ─→ │  ③ 能力发现  │ ─→ │  ④ 执行    │
│  认不认识？  │    │  听不听得懂？ │    │  会不会卡？  │    │  动不动作？ │
│  config_     │    │  nl_         │    │  action_     │    │  projects/   │
│  loader.py   │    │  converter.py│    │  codegen.py  │    │  *template   │
└─────────────┘    └─────────────┘    └─────────────┘    └─────────────┘
                                                                │
                                                                ▼
                                                       ┌─────────────┐
                                                       │  ⑤ 学习沉淀  │
                                                       │  越练越聪明？│
                                                       │  sedimentation│
                                                       │  _service.py │
                                                       └─────────────┘`;

// ─── Tab 4 闭环状态总览表（用户原文）────────────────────────────────
const CLOSED_LOOP_STATUS_TABLE = [
  { key: '1', stage: '1. 录制采集→features', status: 'ok' as const, evidence: 'recording_manager.py L247-L262' },
  { key: '2', stage: '2. features→NLConverter→intent', status: 'ok' as const, evidence: 'nl_converter.py L553-L626' },
  { key: '3', stage: '3. intent→Probe→gap?', status: 'ok' as const, evidence: 'capability_probe_service.py L41-L99' },
  { key: '4', stage: '4. gap?no→LearnedWriter→DB', status: 'ok' as const, evidence: 'capability_learned_writer.py L49-L110' },
  { key: '5', stage: '5. features→YamlWriter→yaml', status: 'ok' as const, evidence: 'recording_gen_yaml_writer.py（B-6 已修复）' },
  { key: '6', stage: '6. yaml→config_loader读取', status: 'ok' as const, evidence: 'config_loader.py L179-L193（B-6 已修复）' },
  { key: '7', stage: '7. config→ActionCodegen路由', status: 'ok' as const, evidence: 'action_codegen.py L111-L156' },
  { key: '8', stage: '8. codegen→Template→Playwright', status: 'ok' as const, evidence: 'form_template.py.tpl L4 L7 L60-L62' },
  { key: '9', stage: '9. 执行时查Learned做fast-path', status: 'fail' as const, evidence: 'Phase 2 未实现——后端端点有但执行侧无调用' },
  { key: '10', stage: '10. 后端API完整性', status: 'ok' as const, evidence: 'CapabilityLearnedController.cs 5 端点' },
];

// ─── Tab 4 闭环流程图（标注断点）────────────────────────────────────
const CLOSED_LOOP_FLOW_DIAGRAM = `录制每步 → NLConverter → Probe Gap → [有gap] → Gap表 ✅
                           ↓ [无gap]
                     LearnedWriter → CapabilityLearned表 ✅
                     YamlWriter → recording.gen.yaml ✅
                           ↓
下次执行 → config_loader读yaml ✅ → ActionCodegen路由 ✅ → Template渲染 ✅ → Playwright执行 ✅
                           ↓
执行结果 → [Phase 2] 查Learned做fast-path ❌ 未实现
                           ↓
                     strengthen/degrade ❌ 未实现`;

// ─── Tab 5 对比表（用户原文）────────────────────────────────────────
const PARADIGM_COMPARISON_TABLE = [
  { key: '1', dimension: '发现问题', before: '执行失败时被动发现', after: '录制时主动发现 gap', status: 'ok' as const },
  { key: '2', dimension: '修复范围', before: '修一个脚本', after: '沉淀一条能力', status: 'ok' as const },
  { key: '3', dimension: '知识留存', before: '无', after: 'DB + 版本化 YAML', status: 'ok' as const },
  { key: '4', dimension: '复用能力', before: '不能', after: '下次执行 fast-path', status: 'fail' as const },
  { key: '5', dimension: '系统行为', before: '更多脚本=更脆弱', after: '更多运行=更智能', status: 'warn' as const },
];

// ─── Component ───────────────────────────────────────────────────────
export default function TechShare() {
  const [activeTab, setActiveTab] = useState('concept');

  return (
    <div className={styles.container}>
      {/* Hero */}
      <div className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>
            <i className="fas fa-chalkboard-teacher" style={{ color: '#c1272d' }} /> 内部技术分享 · 2026-07-09
          </div>
          <h1 className={styles.heroTitle}>从"调试地狱"到"教练带一遍"</h1>
          <div className={styles.heroSubtitle}>
            Testing Coworker 语义层架构与步步沉淀方法论
          </div>
          <p className={styles.heroDesc}>
            这份分享讲清楚一件事：<strong>语义层架构 + 步步沉淀</strong>，
            让系统从"等失败才学一次"变成"教练带一遍，学到 4 层能力"。
            每个说法都有<strong>代码依据</strong>，断点<strong>诚实标注</strong>——
            Phase 2 执行侧 fast-path 未实现，明确标红。
          </p>
          <div className={styles.heroMetaRow}>
            <span className={`${styles.tag} ${styles.tagBlue}`}>
              <i className="fas fa-layer-group" /> 5 个部分
            </span>
            <span className={`${styles.tag} ${styles.tagGreen}`}>
              <i className="fas fa-check-circle" /> 代码依据
            </span>
            <span className={`${styles.tag} ${styles.tagOrange}`}>
              <i className="fas fa-exclamation-triangle" /> 断点诚实
            </span>
            <span className={`${styles.tag} ${styles.tagPurple}`}>
              <i className="fas fa-diagram-project" /> ASCII 图表
            </span>
            <span className={`${styles.tag} ${styles.tagMagenta}`}>
              <i className="fas fa-code" /> 文件+行号
            </span>
          </div>
        </div>
      </div>

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        type="card"
        size="large"
        items={[
          // ─── Tab 1: 先统一概念 ──────────────────────────────────
          {
            key: 'concept',
            label: (<span><AppstoreOutlined /> 1. 先统一概念</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <AppstoreOutlined style={{ color: '#1890ff' }} /> 先统一概念
                  </Title>
                  <Paragraph>
                    <Text strong>一句话核心：</Text>
                    在讲架构之前，先把 14 个核心概念统一一遍——
                    这些概念贯穿整个语义层架构，是后续 4 个部分的基础。
                  </Paragraph>
                </Card>

                <Card title={<span><TableOutlined /> 1.1 概念总览（14 个概念）</span>}>
                  <Paragraph type="secondary">
                    下表列出贯穿整个 Testing Coworker 的 14 个核心概念，
                    每个概念附"通俗解释"和"说明"。
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={CONCEPT_OVERVIEW}
                    rowKey="key"
                    columns={[
                      {
                        title: '#', dataIndex: 'key', key: 'key', width: 50,
                        render: (v: string) => <Text strong>{v}</Text>,
                      },
                      {
                        title: '概念', dataIndex: 'concept', key: 'concept',
                        render: (v: string) => <Text code>{v}</Text>,
                      },
                      {
                        title: '通俗解释', dataIndex: 'plain', key: 'plain',
                        render: (v: string) => <Tag color="magenta">{v}</Tag>,
                      },
                      { title: '说明', dataIndex: 'explain', key: 'explain' },
                    ]}
                  />
                </Card>

                <Card title={<span><CodeOutlined /> 1.2 概念关系图</span>}>
                  <Paragraph type="secondary">
                    从"用户意图"到"适配器执行"的完整链路，
                    IntentHint → 语义快照 → 执行指令 → 适配器。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#096dd9' }}>{CONCEPT_RELATION_DIAGRAM}</pre>
                  <Alert
                    type="info"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="关系图核心"
                    description={(
                      <span>
                        <Text code>IntentHint</Text>（便签）→
                        <Text code> semantic_snapshot</Text>（地图）→
                        <Text code> sample_code</Text>（指令）→
                        <Text code> IExecutor Adapter</Text>（适配器）。
                        沉淀回流靠 <Text code>CapabilityLearned</Text> 表，Phase 2 待实现。
                      </span>
                    )}
                  />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 2: 核心思想 ────────────────────────────────────
          {
            key: 'core',
            label: (<span><BulbOutlined /> 2. 核心思想</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <BulbOutlined style={{ color: '#faad14' }} /> 核心思想
                  </Title>
                  <Paragraph>
                    <Text strong>一句话核心：</Text>
                    "They heal. We evolve."——别人修复，我们进化。
                    录制的正确定位是"喂能力"不是"产脚本"。
                  </Paragraph>
                </Card>

                <Card title={<span><SyncOutlined /> 2.1 "They heal. We evolve."（修复 vs 进化）</span>}>
                  <Paragraph type="secondary">
                    对比"修复式"（heal）和"进化式"（evolve）两种系统行为范式。
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={HEAL_VS_EVOLVE_TABLE}
                    rowKey="key"
                    columns={[
                      { title: '维度', dataIndex: 'dimension', key: 'dimension',
                        render: (v: string) => <Text strong>{v}</Text> },
                      { title: 'They heal（修复）', dataIndex: 'heal', key: 'heal',
                        render: (v: string) => <Text type="secondary">{v}</Text> },
                      { title: 'We evolve（进化）', dataIndex: 'evolve', key: 'evolve',
                        render: (v: string) => <Text strong style={{ color: '#389e0d' }}>{v}</Text> },
                    ]}
                  />
                  <Alert
                    type="success"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="范式核心"
                    description={(
                      <span>
                        修复是"被动、一次性、不可复用"；进化是
                        <Text strong> "主动、持续沉淀、可复用"</Text>。
                        Testing Coworker 走的是进化路线。
                      </span>
                    )}
                  />
                </Card>

                <Card title={<span><AimOutlined /> 2.2 录制的正确定位（误区 vs 正解）</span>}>
                  <Paragraph type="secondary">
                    录制不是"产脚本"，是"喂能力"——产出结构化数据喂给现有执行链路。
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={RECORDING_MISCONCEPTION_TABLE}
                    rowKey="key"
                    columns={[
                      { title: '误区', dataIndex: 'misconception', key: 'misconception',
                        render: (v: string) => <Text type="secondary" delete>{v}</Text> },
                      { title: '正解', dataIndex: 'correct', key: 'correct',
                        render: (v: string) => <Text strong style={{ color: '#389e0d' }}>{v}</Text> },
                      { title: '代码依据', dataIndex: 'evidence', key: 'evidence',
                        render: (v: string) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
                    ]}
                  />
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="关键原则：录制不产出'裸脚本'"
                    description={(
                      <span>
                        录制产出结构化数据（IntentHint + selector + action_pattern），
                        <Text strong> 喂给现有 ActionCodegen 执行链路</Text>，
                        保持执行链路一致性（HEADER + helpers + probe 不丢）。
                      </span>
                    )}
                  />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 3: 五个核心环节 ────────────────────────────────
          {
            key: 'stages',
            label: (<span><ThunderboltOutlined /> 3. 五个核心环节</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ThunderboltOutlined style={{ color: '#722ed1' }} /> 五个核心环节
                  </Title>
                  <Paragraph>
                    <Text strong>一句话核心：</Text>
                    语义定义 → 意图推断 → 能力发现 → 执行 → 学习沉淀，
                    每个环节标注 <StatusTag status="ok" /> / <StatusTag status="warn" /> / <StatusTag status="fail" />。
                  </Paragraph>
                </Card>

                <Card title={<span><AimOutlined /> 五个环节流程图</span>}>
                  <Paragraph type="secondary">
                    用户原文：① 语义定义 → ② 意图推断 → ③ 能力发现 → ④ 执行 → ⑤ 学习沉淀。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 11, lineHeight: 1.5, color: '#722ed1' }}>{FIVE_STAGES_DIAGRAM}</pre>
                </Card>

                {/* ① 语义定义 */}
                <Card title={<span><CodeOutlined /> ① 语义定义（认不认识？） <StatusTag status="ok" /></span>}>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <Text>• 文件：<Text code>config_loader.py</Text></Text>
                    <Text>• 关键方法：<Text code>get_semantic_snapshot()</Text></Text>
                    <Text>• 验证：三层 deep-merge（<Text code>recording.gen.yaml &gt; .gen.yaml &gt; .yaml</Text>），B-6 路径已修复对齐</Text>
                    <Text>• 代码依据：<Text code>config_loader.py L179 L182 L223</Text></Text>
                  </Space>
                </Card>

                {/* ② 意图推断 */}
                <Card title={<span><CodeOutlined /> ② 意图推断（听不听得懂？） <StatusTag status="warn" /></span>}>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <Text>• 文件：<Text code>nl_converter.py</Text></Text>
                    <Text>• 关键方法：<Text code>convert_single_step()</Text></Text>
                    <Text>• 验证：三层兜底 rule→template→LLM。Layer 1+2 完整实现，Layer 3 LLM 是 stub</Text>
                    <Text>• 代码依据：<Text code>nl_converter.py L553-L626</Text>（Layer 3 L679-L708 是 stub）</Text>
                  </Space>
                  <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="诚实标注：Layer 3 LLM 是 stub"
                    description={(
                      <span>
                        Layer 3 LLM 精化未接通，但前两层（rule + template）覆盖常见 case。
                        <Text strong> 复杂意图目前依赖前两层兜底</Text>，LLM 通路待后续接通。
                      </span>
                    )}
                  />
                </Card>

                {/* ③ 能力发现 */}
                <Card title={<span><CodeOutlined /> ③ 能力发现（会不会卡？） <StatusTag status="ok" /></span>}>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <Text>• 文件：<Text code>action_codegen.py</Text> + <Text code>capability_probe_service.py</Text></Text>
                    <Text>• 关键方法：<Text code>build_sample_code()</Text> 路由 + <Text code>probe_and_record()</Text> 主动探查</Text>
                    <Text>• 验证：<Text code>_ACTION_BUILDERS</Text> 通过 <Text code>__init_subclass__</Text> 自动填充（非空），四级路由（sub-action→base→gap→fallback）</Text>
                    <Text>• 代码依据：<Text code>action_codegen.py L111-L156</Text>, <Text code>capability_probe_service.py L41-L99</Text></Text>
                  </Space>
                </Card>

                {/* ④ 执行 */}
                <Card title={<span><CodeOutlined /> ④ 执行（动不动作？） <StatusTag status="ok" /></span>}>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <Text>• 文件：<Text code>projects/*/templates/*.py.tpl</Text>（19 个模板）</Text>
                    <Text>• 验证：模板用 <Text code>{'__INTENT_JSON__'}</Text> + <Text code>{'__SEMANTIC_SNAPSHOT_JSON__'}</Text> 占位符，渲染后真调 Playwright API</Text>
                    <Text>• 代码依据：<Text code>form_template.py.tpl L4 L7 L60-L62 L210-L213</Text></Text>
                  </Space>
                </Card>

                {/* ⑤ 学习沉淀 */}
                <Card title={<span><CodeOutlined /> ⑤ 学习沉淀（越练越聪明？） <StatusTag status="warn" /></span>}>
                  <Space direction="vertical" size="small" style={{ width: '100%' }}>
                    <Text>• 文件：<Text code>sedimentation_service.py</Text> + <Text code>CapabilityLearned</Text> 表</Text>
                    <Text>• 验证：录制侧 4 件事串联完整（NLConverter→Probe→LearnedWriter→YamlWriter）</Text>
                    <Text>• 代码依据：<Text code>sedimentation_service.py L178-L199</Text>, <Text code>CapabilityLearnedController.cs</Text> 5 端点齐全</Text>
                  </Space>
                  <Alert
                    type="error"
                    showIcon
                    style={{ marginTop: 12 }}
                    message="断点：Phase 2 执行侧 fast-path 未实现"
                    description={(
                      <span>
                        <Text strong>CapabilityLearned 表写了但执行时不查</Text>。
                        当前是"单向沉淀"——学会的能力还无法回流到下次执行。
                        Phase 2 需要做：执行前查 CapabilityLearned → 命中则跳过 LLM → 执行后 strengthen/degrade。
                      </span>
                    )}
                  />
                </Card>

                <Card title={<span><BookOutlined /> 五个环节状态汇总</span>}>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', stage: '① 语义定义（认不认识？）', status: 'ok' as const, file: 'config_loader.py' },
                      { key: '2', stage: '② 意图推断（听不听得懂？）', status: 'warn' as const, file: 'nl_converter.py' },
                      { key: '3', stage: '③ 能力发现（会不会卡？）', status: 'ok' as const, file: 'action_codegen.py + capability_probe_service.py' },
                      { key: '4', stage: '④ 执行（动不动作？）', status: 'ok' as const, file: 'projects/*/templates/*.py.tpl' },
                      { key: '5', stage: '⑤ 学习沉淀（越练越聪明？）', status: 'warn' as const, file: 'sedimentation_service.py' },
                    ]}
                    columns={[
                      { title: '环节', dataIndex: 'stage', key: 'stage' },
                      { title: '状态', dataIndex: 'status', key: 'status',
                        render: (v: 'ok' | 'warn' | 'fail') => <StatusTag status={v} /> },
                      { title: '文件', dataIndex: 'file', key: 'file',
                        render: (v: string) => <Text code>{v}</Text> },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 4: 闭环验证 ────────────────────────────────────
          {
            key: 'closedloop',
            label: (<span><ExperimentOutlined /> 4. 闭环验证</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <ExperimentOutlined style={{ color: '#13c2c2' }} /> 闭环验证（诚实评估）
                  </Title>
                  <Paragraph>
                    <Text strong>一句话核心：</Text>
                    前半段（录制→沉淀→写入）✅ 跑通；
                    后半段（沉淀→复用→执行时 fast-path）❌ Phase 2 待实现。
                  </Paragraph>
                </Card>

                <Card title={<span><TableOutlined /> 闭环状态总览表</span>}>
                  <Paragraph type="secondary">
                    10 个环节的闭环状态，每条都有代码依据。第 9 条标红——Phase 2 未实现。
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={CLOSED_LOOP_STATUS_TABLE}
                    rowKey="key"
                    columns={[
                      { title: '环节', dataIndex: 'stage', key: 'stage' },
                      { title: '状态', dataIndex: 'status', key: 'status', width: 130,
                        render: (v: 'ok' | 'warn' | 'fail') => <StatusTag status={v} /> },
                      { title: '证据', dataIndex: 'evidence', key: 'evidence',
                        render: (v: string) => <Text code style={{ fontSize: 12 }}>{v}</Text> },
                    ]}
                  />
                </Card>

                <Card title={<span><CompassOutlined /> 闭环结论</span>}>
                  <Space direction="vertical" size="small">
                    <Text>• 前半段（录制→沉淀→写入）<StatusTag status="ok" /> 跑通</Text>
                    <Text>• 后半段（沉淀→复用→执行时 fast-path）<StatusTag status="fail" /> Phase 2 待实现</Text>
                    <Text>• 当前状态：<Text strong>单向沉淀</Text>（录制时不停往 DB 和 yaml 写，但执行时还没读回来）</Text>
                    <Text>• Phase 2 需要做：执行前查 <Text code>CapabilityLearned</Text> → 命中则跳过 LLM → 执行后 strengthen/degrade</Text>
                  </Space>
                </Card>

                <Card title={<span><CodeOutlined /> 闭环流程图（标注断点）</span>}>
                  <Paragraph type="secondary">
                    红色 ❌ 标注的就是 Phase 2 断点——执行侧 fast-path 和 strengthen/degrade 都未实现。
                  </Paragraph>
                  <pre className={styles.codeBlock} style={{ fontSize: 12, lineHeight: 1.6, color: '#13c2c2' }}>{CLOSED_LOOP_FLOW_DIAGRAM}</pre>
                </Card>

                <Alert
                  type="error"
                  showIcon
                  message="关键断点：第 9 条 fast-path 未实现"
                  description={(
                    <span>
                      <Text code>CapabilityLearnedController.cs</Text> 后端 5 端点齐全（增删改查都有），
                      但<Text strong> 执行侧 OrchestratorStepExecutor 没有调用这些端点</Text>。
                      也就是说：能力沉淀到 DB 了，但执行时不查、不用——这是 Phase 2 的核心工作。
                    </span>
                  )}
                />

                <Card title={<span><BookOutlined /> 技术细节（可折叠）</span>}>
                  <Collapse
                    items={[
                      {
                        key: '1',
                        label: 'Phase 2 需要做什么？',
                        children: (
                          <Space direction="vertical" size="small">
                            <Text>1. 执行前：OrchestratorStepExecutor 路由前查 <Text code>CapabilityLearned</Text></Text>
                            <Text>2. 命中：直接返回 IntentHint + selector，跳过 LLM 推断（fast-path）</Text>
                            <Text>3. 未命中：走现有 LLM 推断链路（fallback）</Text>
                            <Text>4. 执行成功：<Text code>CapabilityLearned.Confidence</Text> 提升（0.7→0.85→1.0）</Text>
                            <Text>5. 执行失败：<Text code>CapabilityLearned.Confidence</Text> 降低（&lt;0.3 → stale）+ 重开 Gap</Text>
                            <Text type="secondary" style={{ marginTop: 8 }}>
                              这一步做完，"单向沉淀"就变成"双向闭环"——系统真正"越练越聪明"。
                            </Text>
                          </Space>
                        ),
                      },
                      {
                        key: '2',
                        label: 'B-6 路径对齐修复说明',
                        children: (
                          <Space direction="vertical" size="small">
                            <Text>• <Text code>recording_gen_yaml_writer.py</Text> 写入路径与 <Text code>config_loader.py</Text> 读取路径已对齐</Text>
                            <Text>• 三层 merge 优先级：<Text code>{'recording.gen.yaml > {project}.yaml > {project}.gen.yaml'}</Text></Text>
                            <Text>• 修复后环节 5（YamlWriter→yaml）和环节 6（yaml→config_loader 读取）都 ✅ 通过</Text>
                          </Space>
                        ),
                      },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },

          // ─── Tab 5: 总结 ────────────────────────────────────────
          {
            key: 'summary',
            label: (<span><TrophyOutlined /> 5. 总结</span>),
            children: (
              <Space direction="vertical" size="large" style={{ width: '100%' }}>
                <Card>
                  <Title level={4} style={{ marginBottom: 12 }}>
                    <TrophyOutlined style={{ color: '#fa8c16' }} /> 从调试地狱到教练带一遍（总结）
                  </Title>
                  <Paragraph>
                    <Text strong>一句话核心：</Text>
                    从"调试地狱"到"教练带一遍"——录制时主动发现 gap + 沉淀能力，
                    系统越来越聪明。<Text strong>前半段已跑通，Phase 2 执行侧复用是下一步。</Text>
                  </Paragraph>
                </Card>

                <Card title={<span><FireOutlined /> 对比表：调试地狱 vs 教练带一遍</span>}>
                  <Paragraph type="secondary">
                    5 个维度的对比，状态列标注实现情况——复用能力 ❌，系统行为 ⚠️。
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={PARADIGM_COMPARISON_TABLE}
                    rowKey="key"
                    columns={[
                      { title: '维度', dataIndex: 'dimension', key: 'dimension',
                        render: (v: string) => <Text strong>{v}</Text> },
                      { title: '调试地狱（之前）', dataIndex: 'before', key: 'before',
                        render: (v: string) => <Text type="secondary">{v}</Text> },
                      { title: '教练带一遍（现在）', dataIndex: 'after', key: 'after',
                        render: (v: string) => <Text strong style={{ color: '#389e0d' }}>{v}</Text> },
                      { title: '状态', dataIndex: 'status', key: 'status', width: 130,
                        render: (v: 'ok' | 'warn' | 'fail') => <StatusTag status={v} /> },
                    ]}
                  />
                </Card>

                <Card title={<span><BulbOutlined /> 状态解读</span>}>
                  <Space direction="vertical" size="middle" style={{ width: '100%' }}>
                    <Card size="small" type="inner" style={{ borderLeft: '4px solid #52c41a' }}>
                      <Space size="small">
                        <StatusTag status="ok" />
                        <Text strong>已实现：发现问题 / 修复范围 / 知识留存</Text>
                      </Space>
                      <Paragraph style={{ marginBottom: 0, marginTop: 4 }}>
                        录制时主动发现 gap（CapabilityProbeService）、沉淀一条能力（4 件事）、
                        知识留存到 DB + 版本化 YAML。<Text type="secondary"> 前半段闭环已跑通。</Text>
                      </Paragraph>
                    </Card>

                    <Card size="small" type="inner" style={{ borderLeft: '4px solid #faad14' }}>
                      <Space size="small">
                        <StatusTag status="warn" />
                        <Text strong>部分实现：系统行为（更多运行=更智能）</Text>
                      </Space>
                      <Paragraph style={{ marginBottom: 0, marginTop: 4 }}>
                        录制侧不停往 DB 和 yaml 写（前半段已实现），
                        但执行侧还没读回来（Phase 2 待实现）。<Text type="secondary"> 当前是"单向沉淀"。</Text>
                      </Paragraph>
                    </Card>

                    <Card size="small" type="inner" style={{ borderLeft: '4px solid #f5222d' }}>
                      <Space size="small">
                        <StatusTag status="fail" />
                        <Text strong>未实现：复用能力（下次执行 fast-path）</Text>
                      </Space>
                      <Paragraph style={{ marginBottom: 0, marginTop: 4 }}>
                        CapabilityLearned 表写了但执行时不查。<Text type="secondary"> Phase 2 核心工作：
                        执行前查 Learned → 命中跳过 LLM → 执行后 strengthen/degrade。</Text>
                      </Paragraph>
                    </Card>
                  </Space>
                </Card>

                <Card title={<span><CompassOutlined /> Phase 2 路线图</span>}>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', step: 'Step 1', work: 'OrchestratorStepExecutor 路由前查 CapabilityLearned', status: 'fail' as const },
                      { key: '2', step: 'Step 2', work: '命中 → 返回 IntentHint + selector，跳过 LLM', status: 'fail' as const },
                      { key: '3', step: 'Step 3', work: '未命中 → 走现有 LLM 推断链路（fallback）', status: 'fail' as const },
                      { key: '4', step: 'Step 4', work: '执行成功 → Confidence 0.7→0.85→1.0（strengthen）', status: 'fail' as const },
                      { key: '5', step: 'Step 5', work: '执行失败 → Confidence 降低 + 重开 Gap（degrade）', status: 'fail' as const },
                    ]}
                    columns={[
                      { title: '阶段', dataIndex: 'step', key: 'step', width: 80,
                        render: (v: string) => <Tag color="red">{v}</Tag> },
                      { title: '工作内容', dataIndex: 'work', key: 'work' },
                      { title: '状态', dataIndex: 'status', key: 'status', width: 130,
                        render: (v: 'ok' | 'warn' | 'fail') => <StatusTag status={v} /> },
                    ]}
                  />
                </Card>

                <Alert
                  type="success"
                  showIcon
                  message="一句话总结"
                  description={(
                    <span>
                      从"调试地狱"到"教练带一遍"——
                      <Text strong> 录制时主动发现 gap + 沉淀能力，系统越来越聪明</Text>。
                      前半段已跑通，Phase 2 执行侧复用是下一步。
                    </span>
                  )}
                />

                <Card title={<span><DatabaseOutlined /> 关键文件索引（代码依据汇总）</span>}>
                  <Paragraph type="secondary">
                    本分享所有说法的代码依据，按文件汇总，便于回溯验证。
                  </Paragraph>
                  <Table
                    size="small"
                    pagination={false}
                    dataSource={[
                      { key: '1', file: 'config_loader.py', lines: 'L179 L182 L223', purpose: '三层 deep-merge，get_semantic_snapshot' },
                      { key: '2', file: 'nl_converter.py', lines: 'L553-L626（L679-L708 stub）', purpose: 'convert_single_step 三层兜底' },
                      { key: '3', file: 'action_codegen.py', lines: 'L111-L156', purpose: 'build_sample_code 四级路由' },
                      { key: '4', file: 'capability_probe_service.py', lines: 'L41-L99', purpose: 'probe_and_record 主动探查' },
                      { key: '5', file: 'form_template.py.tpl', lines: 'L4 L7 L60-L62 L210-L213', purpose: '占位符渲染 + Playwright 调用' },
                      { key: '6', file: 'sedimentation_service.py', lines: 'L178-L199', purpose: '录制侧 4 件事串联' },
                      { key: '7', file: 'recording_manager.py', lines: 'L247-L262', purpose: 'features 采集' },
                      { key: '8', file: 'capability_learned_writer.py', lines: 'L49-L110', purpose: 'LearnedWriter 写 DB' },
                      { key: '9', file: 'recording_gen_yaml_writer.py', lines: '全文（B-6 已修复）', purpose: 'YamlWriter 写 yaml' },
                      { key: '10', file: 'CapabilityLearnedController.cs', lines: '5 端点', purpose: '后端 API 完整性' },
                    ]}
                    columns={[
                      { title: '文件', dataIndex: 'file', key: 'file',
                        render: (v: string) => <Text code>{v}</Text> },
                      { title: '行号', dataIndex: 'lines', key: 'lines',
                        render: (v: string) => <Text code style={{ color: '#c41d7f' }}>{v}</Text> },
                      { title: '用途', dataIndex: 'purpose', key: 'purpose' },
                    ]}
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
