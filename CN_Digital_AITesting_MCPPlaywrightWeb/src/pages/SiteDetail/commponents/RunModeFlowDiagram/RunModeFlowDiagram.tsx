/**
 * RunModeFlowDiagram — Visual documentation of the Run From Start / Re-harness
 * / Run Standard interaction flow (Spec: deprecate-run-from-start-for-harness).
 *
 * WHY THIS FILE EXISTS
 * ─────────────────────
 * The "Run From Start" button was redefined in the spec. Its old behavior
 * (standardize + auto-regenerate variables) caused duplicate-key conflicts
 * that wiped user-edited variable names. This component documents the NEW
 * responsibilities of each button so every team member has a single source
 * of truth for the run-flow architecture.
 *
 * WHAT IT SHOWS
 * ─────────────
 * 1. AS-IS vs TO-BE comparison for Run From Start
 * 2. Button responsibility matrix (who does what)
 * 3. Recommended user flow (first-time / re-run / clear-lock)
 * 4. IntentHint awareness: missing-detection + dialog
 *
 * PLACEMENT
 * ─────────
 * Rendered inside the TestCase page via a "Flow Diagram" / "流程图" button
 * in TestCaseInfoSection. Opens a Modal so it doesn't bloat the main page.
 *
 * DESIGN
 * ──────
 * Microsoft Fluent-inspired card layout (per user preference):
 *   - Soft elevation, rounded corners, neutral background
 *   - Bilingual labels (中文 + English)
 *   - Pure HTML/CSS flow boxes (no Mermaid dependency)
 *   - Ant Design components for consistency
 */
import React, { useState } from 'react';
import { Modal, Tabs, Card, Tag, Typography, Alert, Divider, Space, Row, Col } from 'antd';
import {
  ApartmentOutlined,
  InfoCircleOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  WarningOutlined,
  ArrowDownOutlined,
} from '@ant-design/icons';
import './RunModeFlowDiagram.less';

const { Paragraph, Text } = Typography;

interface RunModeFlowDiagramProps {
  open: boolean;
  onClose: () => void;
}

// ── Flow box primitives (pure HTML/CSS, no Mermaid) ───────────────────────

type BoxKind = 'default' | 'warn' | 'error' | 'good' | 'info' | 'new';

interface FlowBoxProps {
  kind?: BoxKind;
  title: string;
  subtitle?: string;
  detail?: string;
  tag?: string;
  tagColor?: string;
  width?: string;
}

function FlowBox({
  kind = 'default',
  title,
  subtitle,
  detail,
  tag,
  tagColor = 'blue',
  width = '100%',
}: FlowBoxProps) {
  return (
    <div className={`flow-box flow-box--${kind}`} style={{ width }}>
      {tag && (
        <div className="flow-box__tag">
          <Tag color={tagColor}>{tag}</Tag>
        </div>
      )}
      <div className="flow-box__title">{title}</div>
      {subtitle && <div className="flow-box__subtitle">{subtitle}</div>}
      {detail && <div className="flow-box__detail">{detail}</div>}
    </div>
  );
}

function FlowArrowDown({ label }: { label?: string }) {
  return (
    <div className="flow-arrow flow-arrow--down">
      <ArrowDownOutlined />
      {label && <span className="flow-arrow__label">{label}</span>}
    </div>
  );
}

// ── AS-IS flow ────────────────────────────────────────────────────────────

function AsIsFlow() {
  return (
    <div className="flow-chain">
      <FlowBox title="用户点击 Run From Start" subtitle="User clicks Run From Start" />
      <FlowArrowDown />
      <FlowBox
        kind="error"
        tag="⚠️ 问题 1"
        tagColor="red"
        title="ProcessTestCaseVariables"
        subtitle="重新标准化 (Re-standardize)"
        detail="与 harness 标准化职责重复，覆盖已有 TSC"
      />
      <FlowArrowDown />
      <FlowBox
        kind="error"
        tag="⚠️ 问题 2"
        tagColor="red"
        title="SaveVariableContracts"
        subtitle="autoGenerate = true"
        detail="从 step 文本重新生成变量契约 → 覆盖用户编辑的变量名 → duplicate key"
      />
      <FlowArrowDown />
      <FlowBox
        kind="good"
        tag="✅ 核心价值"
        tagColor="green"
        title="EnqueueTestCase"
        subtitle="CleanLockRecords = true"
        detail="清空 lock + IsRunFromStart = true"
      />
      <FlowArrowDown />
      <FlowBox
        kind="good"
        title="Orchestrator"
        subtitle="runMode = start"
        detail="全部步骤走 AI 路由"
      />
    </div>
  );
}

// ── TO-BE flow ────────────────────────────────────────────────────────────

function ToBeFlow() {
  return (
    <div className="flow-chain">
      <FlowBox title="用户点击 Run From Start" subtitle="User clicks Run From Start" />
      <FlowArrowDown />
      <FlowBox
        kind="new"
        tag="🆕 新增"
        tagColor="blue"
        title="前端 IntentHint 检查"
        subtitle="Frontend IntentHint check"
        detail="有缺失 → 弹确认对话框（继续运行 / 先去 Re-harness / 编辑 IntentHint）"
      />
      <FlowArrowDown label="用户选择「继续运行」" />
      <FlowBox
        kind="new"
        tag="🆕 新增"
        tagColor="blue"
        title="后端 TSC 空检查"
        subtitle="Backend TSC empty check"
        detail="TSC 为空 → 阻止运行，提示「请先 Re-harness 标准化」"
      />
      <FlowArrowDown label="TSC 非空" />
      <FlowBox
        kind="good"
        tag="✅ 保留"
        tagColor="green"
        title="ValidateSuiteOutVariable"
        subtitle="验证 Out 变量唯一性"
      />
      <FlowArrowDown />
      <div className="flow-removed">
        <CloseCircleOutlined style={{ color: '#cf1322' }} />
        <span>
          <Text delete>ProcessTestCaseVariables</Text> — 已移除（不再标准化）
        </span>
      </div>
      <FlowArrowDown />
      <FlowBox
        kind="good"
        tag="✅ 智能合并"
        tagColor="green"
        title="SaveVariableContracts(autoGenerate=true)"
        subtitle="Smart-Sync (slot-match)"
        detail="新增变量 → INSERT；已存在槽位（TestCaseId+ContractType+step_no）→ UPDATE；删除步骤 → 软删除。保留用户编辑的 UserVarName"
      />
      <FlowArrowDown />
      <FlowBox
        kind="good"
        tag="✅ 保留"
        tagColor="green"
        title="EnqueueTestCase"
        subtitle="CleanLockRecords = true"
        detail="保留 TSC / IntentHint"
      />
      <FlowArrowDown />
      <FlowBox
        kind="good"
        title="Orchestrator"
        subtitle="runMode = start"
        detail="清 lock + 全部走 AI 路由 + 保留所有数据"
      />
    </div>
  );
}

// ── Re-harness flow ───────────────────────────────────────────────────────

function ReHarnessFlow() {
  return (
    <div className="flow-chain">
      <FlowBox title="用户点击 Re-harness This Case" subtitle="User clicks Re-harness" />
      <FlowArrowDown />
      <FlowBox
        kind="info"
        title="HarnessBLL.StartCasePipeline"
        subtitle="异步后台执行 (async background)"
        detail="返回 jobId，前端通过 Harness Console 查看进度"
      />
      <FlowArrowDown />
      <FlowBox
        kind="good"
        tag="✅ 正确入口"
        tagColor="green"
        title="Harness 标准化 (Python)"
        subtitle="batch_standardizer.py"
        detail="从 TestCaseDetail 生成 TSC + IntentHint，保留已有变量契约"
      />
      <FlowArrowDown />
      <FlowBox
        kind="info"
        title="Resolver 阶段（可选）"
        subtitle="Resolver stage (optional)"
        detail="解析变量、选择器等"
      />
      <FlowArrowDown />
      <FlowBox
        kind="info"
        title="完成"
        subtitle="Done"
        detail="用户手动点击 Run Standard 执行（不会自动运行）"
      />
    </div>
  );
}

// ── Button responsibility matrix ──────────────────────────────────────────

interface ButtonRow {
  button: string;
  buttonEn: string;
  color: string;
  standardize: 'yes' | 'no' | 'removed';
  variables: 'preserve' | 'regenerate' | 'removed' | 'smart-sync';
  intentHint: 'preserve' | 'generate' | 'check';
  lockAction: 'clear' | 'route' | 'none';
}

const BUTTON_MATRIX: ButtonRow[] = [
  {
    button: 'Run From Start',
    buttonEn: '从零执行',
    color: 'blue',
    standardize: 'removed',
    variables: 'smart-sync',
    intentHint: 'check',
    lockAction: 'clear',
  },
  {
    button: 'Run Standard',
    buttonEn: '标准运行',
    color: 'green',
    standardize: 'no',
    variables: 'smart-sync',
    intentHint: 'preserve',
    lockAction: 'route',
  },
  {
    button: 'Re-harness This Case',
    buttonEn: '重新标准化',
    color: 'orange',
    standardize: 'yes',
    variables: 'preserve',
    intentHint: 'generate',
    lockAction: 'none',
  },
  {
    button: 'Edit IntentHint',
    buttonEn: '编辑意图',
    color: 'purple',
    standardize: 'no',
    variables: 'preserve',
    intentHint: 'preserve',
    lockAction: 'none',
  },
];

function renderStandardizeCell(v: ButtonRow['standardize']): React.ReactNode {
  if (v === 'yes') return <Tag color="orange">✓ 生成 Generate</Tag>;
  if (v === 'removed') return <Tag color="red">✗ 已移除 Removed</Tag>;
  return <Tag>— 不涉及 N/A</Tag>;
}

function renderVariablesCell(v: ButtonRow['variables']): React.ReactNode {
  if (v === 'regenerate') return <Tag color="red">⚠ 重新生成 Regenerate</Tag>;
  if (v === 'smart-sync') return <Tag color="blue">🔄 智能合并 Smart-Sync</Tag>;
  return <Tag color="green">✓ 保留 Preserve</Tag>;
}

function renderIntentHintCell(v: ButtonRow['intentHint']): React.ReactNode {
  if (v === 'generate') return <Tag color="orange">✓ 生成 Generate</Tag>;
  if (v === 'check') return <Tag color="blue">🔍 检查 Check</Tag>;
  return <Tag color="green">✓ 保留 Preserve</Tag>;
}

function renderLockCell(v: ButtonRow['lockAction']): React.ReactNode {
  if (v === 'clear') return <Tag color="blue">清空 Clear</Tag>;
  if (v === 'route') return <Tag color="green">per-step 路由 Route</Tag>;
  return <Tag>— 不涉及 N/A</Tag>;
}

function ButtonMatrix() {
  return (
    <Card size="small" bordered={false} style={{ overflowX: 'auto' }}>
      <table className="matrix-table">
        <thead>
          <tr>
            <th>按钮 Button</th>
            <th>标准化 Standardize</th>
            <th>变量 Variables</th>
            <th>IntentHint</th>
            <th>Lock</th>
          </tr>
        </thead>
        <tbody>
          {BUTTON_MATRIX.map((row) => (
            <tr key={row.button}>
              <td>
                <div style={{ display: 'flex', flexDirection: 'column' }}>
                  <Tag color={row.color} style={{ marginBottom: 4 }}>
                    {row.button}
                  </Tag>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {row.buttonEn}
                  </Text>
                </div>
              </td>
              <td>{renderStandardizeCell(row.standardize)}</td>
              <td>{renderVariablesCell(row.variables)}</td>
              <td>{renderIntentHintCell(row.intentHint)}</td>
              <td>{renderLockCell(row.lockAction)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

// ── Overview architecture diagram (pure HTML) ─────────────────────────────

function OverviewDiagram() {
  return (
    <div className="overview-diagram">
      <div className="overview-source">
        <FlowBox title="TestCase 页面" subtitle="TestCase Page" width="160px" />
      </div>
      <FlowArrowDown label="用户意图 / User Intent" />
      <div className="overview-branches">
        <div className="overview-branch">
          <FlowBox
            kind="warn"
            tag="标准化"
            tagColor="orange"
            title="Re-harness"
            subtitle="重新标准化"
            detail="生成 TSC + IntentHint"
            width="160px"
          />
          <FlowArrowDown label="输出" />
          <FlowBox kind="info" title="TSC + IntentHint" subtitle="标准化数据" width="160px" />
        </div>
        <div className="overview-branch">
          <FlowBox
            kind="info"
            tag="清lock重跑"
            tagColor="blue"
            title="Run From Start"
            subtitle="从零执行"
            detail="清 lock + AI 路由"
            width="160px"
          />
          <FlowArrowDown label="清空" />
          <FlowBox kind="info" title="Lock Records" subtitle="锁定记录" width="160px" />
        </div>
        <div className="overview-branch">
          <FlowBox
            kind="good"
            tag="正常执行"
            tagColor="green"
            title="Run Standard"
            subtitle="标准运行"
            detail="per-step 路由"
            width="160px"
          />
          <FlowArrowDown label="执行" />
          <FlowBox kind="info" title="Execution" subtitle="执行结果" width="160px" />
        </div>
        <div className="overview-branch">
          <FlowBox
            kind="info"
            tag="编辑"
            tagColor="purple"
            title="Edit IntentHint"
            subtitle="编辑意图"
            detail="手动编辑"
            width="160px"
          />
          <FlowArrowDown label="保留" />
          <FlowBox kind="info" title="Variable Contracts" subtitle="变量契约（用户编辑）" width="160px" />
        </div>
      </div>
      <div className="overview-note">
        <InfoCircleOutlined style={{ marginRight: 6 }} />
        所有运行按钮均「保留」TSC、变量契约、IntentHint — 不覆盖用户编辑的数据。
        All run buttons PRESERVE TSC, variable contracts, and IntentHint — never overwrite user-edited data.
      </div>
    </div>
  );
}

// ── User flow scenarios ───────────────────────────────────────────────────

function UserFlows() {
  return (
    <Row gutter={16}>
      <Col span={8}>
        <Card
          size="small"
          title={
            <span>
              <Tag color="orange">场景 1</Tag> 首次/重新标准化
              <br />
              <Text type="secondary" style={{ fontSize: 12 }}>
                First-time / Re-standardize
              </Text>
            </span>
          }
          bordered={false}
        >
          <div className="scenario-chain">
            <FlowBox kind="warn" title="Re-harness This Case" detail="标准化" />
            <FlowArrowDown />
            <FlowBox kind="info" title="检查 IntentHint" detail="是否完整" />
            <FlowArrowDown />
            <FlowBox kind="info" title="编辑变量契约" detail="StepEditor" />
            <FlowArrowDown />
            <FlowBox kind="good" title="Run Standard" detail="执行" />
          </div>
        </Card>
      </Col>
      <Col span={8}>
        <Card
          size="small"
          title={
            <span>
              <Tag color="blue">场景 2</Tag> 清 lock 重新跑
              <br />
              <Text type="secondary" style={{ fontSize: 12 }}>
                Clear lock & re-run
              </Text>
            </span>
          }
          bordered={false}
        >
          <div className="scenario-chain">
            <FlowBox kind="info" title="确认 TSC 非空" detail="已标准化过" />
            <FlowArrowDown />
            <FlowBox kind="info" title="Run From Start" detail="清 lock + AI" />
            <FlowArrowDown label="IntentHint 缺失?" />
            <FlowBox kind="new" title="弹窗选择处理方式" detail="继续 / Re-harness / 编辑" />
            <FlowArrowDown />
            <FlowBox kind="good" title="保留所有数据" detail="TSC/变量/IntentHint 不变" />
          </div>
        </Card>
      </Col>
      <Col span={8}>
        <Card
          size="small"
          title={
            <span>
              <Tag color="green">场景 3</Tag> 正常运行
              <br />
              <Text type="secondary" style={{ fontSize: 12 }}>
                Normal run
              </Text>
            </span>
          }
          bordered={false}
        >
          <div className="scenario-chain">
            <FlowBox kind="info" title="确认 TSC + IntentHint" detail="完整" />
            <FlowArrowDown />
            <FlowBox kind="info" title="确认变量契约" detail="已配置" />
            <FlowArrowDown />
            <FlowBox kind="good" title="Run Standard" detail="per-step 路由" />
            <FlowArrowDown />
            <FlowBox kind="good" title="所有数据保留" detail="不变" />
          </div>
        </Card>
      </Col>
    </Row>
  );
}

// ── Main component ────────────────────────────────────────────────────────

export default function RunModeFlowDiagram({ open, onClose }: RunModeFlowDiagramProps) {
  const [activeTab, setActiveTab] = useState('overview');

  return (
    <Modal
      title={
        <Space>
          <ApartmentOutlined />
          <span>运行模式流程图 / Run Mode Flow Diagram</span>
        </Space>
      }
      open={open}
      onCancel={onClose}
      footer={null}
      width={1100}
      styles={{ body: { maxHeight: '80vh', overflow: 'auto' } }}
    >
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          {
            key: 'overview',
            label: (
              <span>
                <ApartmentOutlined /> 总览 Overview
              </span>
            ),
            children: (
              <div style={{ padding: '8px 4px' }}>
                <Alert
                  type="info"
                  showIcon
                  icon={<InfoCircleOutlined />}
                  message="运行模式架构总览 / Run Mode Architecture Overview"
                  description="本图展示 4 个核心按钮的职责分工与数据流。每个按钮只负责一件事，数据之间通过「保留 (preserve)」传递，避免覆盖用户编辑的数据。"
                  style={{ marginBottom: 16 }}
                />
                <Card size="small" style={{ marginBottom: 16, background: '#fafbfc' }} bordered={false}>
                  <OverviewDiagram />
                </Card>
                <Card size="small" title="设计原则 / Design Principles" bordered={false}>
                  <ul style={{ margin: 0, paddingLeft: 20, lineHeight: 2 }}>
                    <li>
                      <Text strong>职责分离 / Separation of Concerns</Text>：标准化、运行、变量管理是独立职责，不耦合。
                    </li>
                    <li>
                      <Text strong>数据保留 / Data Preservation</Text>：运行流程不覆盖用户编辑的 TSC、变量契约、IntentHint。
                    </li>
                    <li>
                      <Text strong>缺失感知 / Missingness Awareness</Text>：IntentHint 或 TSC 缺失时主动提醒用户。
                    </li>
                    <li>
                      <Text strong>引导提示 / Guidance</Text>：按钮 tooltip 说明适用场景，避免误操作。
                    </li>
                  </ul>
                </Card>
              </div>
            ),
          },
          {
            key: 'as-is-vs-to-be',
            label: (
              <span>
                <WarningOutlined /> AS-IS vs TO-BE
              </span>
            ),
            children: (
              <div style={{ padding: '8px 4px' }}>
                <Alert
                  type="warning"
                  showIcon
                  message="Run From Start 行为变更 / Run From Start Behavior Change"
                  description="Run From Start 原本耦合了「标准化 + 变量自动生成 + 清lock执行」。标准化已迁移到 harness，变量自动生成会覆盖用户编辑导致 duplicate key。本次变更移除这两个有害步骤。"
                  style={{ marginBottom: 16 }}
                />
                <Row gutter={16}>
                  <Col span={12}>
                    <Card
                      title={
                        <span>
                          <CloseCircleOutlined style={{ color: '#cf1322' }} /> AS-IS 当前流程
                        </span>
                      }
                      size="small"
                      style={{ marginBottom: 16 }}
                    >
                      <AsIsFlow />
                    </Card>
                  </Col>
                  <Col span={12}>
                    <Card
                      title={
                        <span>
                          <CheckCircleOutlined style={{ color: '#389e0d' }} /> TO-BE 目标流程
                        </span>
                      }
                      size="small"
                      style={{ marginBottom: 16 }}
                    >
                      <ToBeFlow />
                    </Card>
                  </Col>
                </Row>
                <Card size="small" title="关键差异 / Key Differences" bordered={false}>
                  <table className="matrix-table">
                    <thead>
                      <tr>
                        <th>环节 / Step</th>
                        <th>AS-IS</th>
                        <th>TO-BE</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>标准化 Standardize</td>
                        <td style={{ color: '#cf1322' }}>✓ ProcessTestCaseVariables</td>
                        <td style={{ color: '#389e0d' }}>✗ 已移除</td>
                      </tr>
                      <tr>
                        <td>变量生成 Variables</td>
                        <td style={{ color: '#cf1322' }}>✓ autoGenerate=true (盲覆盖 Blind Overwrite)</td>
                        <td style={{ color: '#389e0d' }}>✓ autoGenerate=true (智能合并 Smart-Sync)</td>
                      </tr>
                      <tr>
                        <td>清 Lock</td>
                        <td style={{ color: '#389e0d' }}>✓ CleanLockRecords=true</td>
                        <td style={{ color: '#389e0d' }}>✓ 不变</td>
                      </tr>
                      <tr>
                        <td>AI 路由</td>
                        <td style={{ color: '#389e0d' }}>✓ runMode=start</td>
                        <td style={{ color: '#389e0d' }}>✓ 不变</td>
                      </tr>
                      <tr>
                        <td>TSC 空检查</td>
                        <td style={{ color: '#8c8c8c' }}>— 无</td>
                        <td style={{ color: '#1890ff' }}>🆕 阻止运行</td>
                      </tr>
                      <tr>
                        <td>IntentHint 检查</td>
                        <td style={{ color: '#8c8c8c' }}>— 无</td>
                        <td style={{ color: '#1890ff' }}>🆕 前端提醒</td>
                      </tr>
                    </tbody>
                  </table>
                </Card>
              </div>
            ),
          },
          {
            key: 'button-matrix',
            label: (
              <span>
                <InfoCircleOutlined /> 按钮职责 Button Matrix
              </span>
            ),
            children: (
              <div style={{ padding: '8px 4px' }}>
                <Alert
                  type="info"
                  showIcon
                  message="按钮职责矩阵 / Button Responsibility Matrix"
                  description="每个按钮只做一件事，数据通过「保留 (preserve)」传递。用户编辑过的变量契约、TSC、IntentHint 不会被运行流程覆盖。"
                  style={{ marginBottom: 16 }}
                />
                <ButtonMatrix />
                <Divider />
                <Card size="small" title="按钮 Tooltip 文案 / Button Tooltip Text" bordered={false}>
                  <Space direction="vertical" style={{ width: '100%' }}>
                    <div>
                      <Tag color="blue">Run From Start</Tag>
                      <Text>"清空 lock，所有步骤走 AI 重新执行（智能同步变量，不重新标准化）"</Text>
                      <br />
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        "Clear lock, all steps run via AI route (smart-syncs variables, no re-standardization)"
                      </Text>
                    </div>
                    <div>
                      <Tag color="green">Run Standard</Tag>
                      <Text>"按 lock 状态路由，lock 步骤走脚本，非 lock 走 AI"</Text>
                      <br />
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        "Per-step routing: locked steps use lock scripts, unlocked steps use AI"
                      </Text>
                    </div>
                    <div>
                      <Tag color="orange">Re-harness This Case</Tag>
                      <Text>"重新标准化步骤，生成 IntentHint（保留变量契约）"</Text>
                      <br />
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        "Re-standardize steps, generate IntentHint (preserves variable contracts)"
                      </Text>
                    </div>
                    <div>
                      <Tag color="purple">Edit IntentHint</Tag>
                      <Text>"手动编辑步骤的意图提示"</Text>
                      <br />
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        "Manually edit step intent hints"
                      </Text>
                    </div>
                  </Space>
                </Card>
              </div>
            ),
          },
          {
            key: 're-harness',
            label: (
              <span>
                <CheckCircleOutlined /> Re-harness 流程
              </span>
            ),
            children: (
              <div style={{ padding: '8px 4px' }}>
                <Alert
                  type="success"
                  showIcon
                  message="Re-harness 流程（不变）/ Re-harness Flow (Unchanged)"
                  description="Re-harness 是正确的标准化入口。它通过 Python harness 异步执行标准化，生成 TSC + IntentHint，保留已有变量契约。标准化完成后，用户需手动点击 Run Standard 执行。"
                  style={{ marginBottom: 16 }}
                />
                <Card size="small" bordered={false} style={{ background: '#fafbfc' }}>
                  <div className="flow-chain flow-chain--horizontal">
                    <ReHarnessFlow />
                  </div>
                </Card>
                <Card size="small" title="技术细节 / Technical Details" bordered={false} style={{ marginTop: 16 }}>
                  <Paragraph>
                    <Text strong>API:</Text> <Text code>POST /api/Harness/RunCase</Text>
                  </Paragraph>
                  <Paragraph>
                    <Text strong>参数:</Text> <Text code>{`{ caseId, stages: 'standardize,resolver' }`}</Text>
                  </Paragraph>
                  <Paragraph>
                    <Text strong>返回:</Text> <Text code>{`{ jobId, status: 'running' }`}</Text> — 异步执行，前端通过 Harness Console 查看进度。
                  </Paragraph>
                  <Paragraph>
                    <Text strong>关键文件:</Text>
                    <ul style={{ margin: '4px 0', paddingLeft: 20 }}>
                      <li>
                        <Text code>HarnessController.RunCase</Text> — 后端入口
                      </li>
                      <li>
                        <Text code>HarnessBLL.StartCasePipeline</Text> — 启动异步 pipeline
                      </li>
                      <li>
                        <Text code>batch_standardizer.py</Text> — Python 标准化脚本（支持 --case-id 单 case 重跑）
                      </li>
                    </ul>
                  </Paragraph>
                </Card>
              </div>
            ),
          },
          {
            key: 'user-flows',
            label: (
              <span>
                <ApartmentOutlined /> 用户流程 User Flows
              </span>
            ),
            children: (
              <div style={{ padding: '8px 4px' }}>
                <Alert
                  type="info"
                  showIcon
                  message="推荐用户流程 / Recommended User Flows"
                  description="根据用户意图选择正确的按钮组合。首次使用、清 lock 重跑、正常执行三种场景对应不同入口。"
                  style={{ marginBottom: 16 }}
                />
                <UserFlows />
              </div>
            ),
          },
        ]}
      />
    </Modal>
  );
}
