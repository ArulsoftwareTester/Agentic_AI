import React from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Alert,
  Button,
  Card,
  List,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import {
  ArrowLeftOutlined,
  BookOutlined,
  CheckCircleOutlined,
  InfoCircleOutlined,
  MinusOutlined,
} from '@ant-design/icons';
// Reuse the canonical stage list + cases-driven skip set from
// PipelineStageMap (single source of truth — this page must NOT duplicate
// the stage catalog; see spec acceptance point).
import {
  CANONICAL_STAGES,
  CASES_DRIVEN_SKIP_STAGES,
} from '../HarnessConsole/PipelineStageMap';

/**
 * Harness Principle — standalone explainer page for the two harness entry
 * modes (source-driven / cases-driven). Reached from the info icon on the
 * EntrySelector mode cards in Harness Console.
 *
 * Contents:
 *   1. Dual tabs — per-mode principle walkthrough (wave-pipeline cases-only
 *      flow vs full 14-stage source-driven chain).
 *   2. Stage-difference comparison table — built from CANONICAL_STAGES +
 *      CASES_DRIVEN_SKIP_STAGES imported from PipelineStageMap.tsx.
 *   3. Consistency annotation list — shared / source-only / case-only facts.
 *
 * Route: /harness-principle?mode=source-driven|cases-driven
 * (the `mode` param selects the initially active tab).
 */

const { Title, Paragraph, Text } = Typography;

// Behavior labels for the comparison table (cases-only policy wording).
const CASE_DRIVEN_SKIP_LABEL = 'skip（cases-only 策略）';
const CASE_DRIVEN_RUN_LABEL = 'run/advisory（cases-only 策略）';
const SOURCE_DRIVEN_RUN_LABEL = '完整执行（14 阶段全链路）';

interface ComparisonRow {
  key: string;
  name: string;
  desc: string;
  caseDriven: string;
  sourceDriven: string;
}

// Comparison table rows are DERIVED from the imported constants —
// no stage list is rewritten here.
const COMPARISON_ROWS: ComparisonRow[] = CANONICAL_STAGES.map((s) => ({
  key: s.key,
  name: s.name,
  desc: s.desc,
  caseDriven: CASES_DRIVEN_SKIP_STAGES.has(s.key)
    ? CASE_DRIVEN_SKIP_LABEL
    : CASE_DRIVEN_RUN_LABEL,
  sourceDriven: SOURCE_DRIVEN_RUN_LABEL,
}));

const COMPARISON_COLUMNS = [
  {
    title: 'Stage',
    dataIndex: 'name',
    key: 'name',
    width: 190,
    render: (name: string, row: ComparisonRow) => (
      <Tooltip title={row.desc}>
        <Text strong style={{ fontSize: 12 }}>
          {name}
        </Text>
      </Tooltip>
    ),
  },
  {
    title: 'Case-Driven 行为',
    dataIndex: 'caseDriven',
    key: 'caseDriven',
    width: 240,
    render: (label: string) => (
      <Tag
        icon={label === CASE_DRIVEN_SKIP_LABEL ? <MinusOutlined /> : <CheckCircleOutlined />}
        color={label === CASE_DRIVEN_SKIP_LABEL ? 'orange' : 'green'}
        style={{ fontSize: 11 }}
      >
        {label}
      </Tag>
    ),
  },
  {
    title: 'Source-Driven 行为',
    dataIndex: 'sourceDriven',
    key: 'sourceDriven',
    render: () => (
      <Tag icon={<CheckCircleOutlined />} color="blue" style={{ fontSize: 11 }}>
        {SOURCE_DRIVEN_RUN_LABEL}
      </Tag>
    ),
  },
];

// Consistency annotation rows (static, already-verified facts).
const CONSISTENCY_ITEMS = [
  {
    key: 'shared',
    scope: '共享',
    scopeColor: 'blue',
    text: 'element_registry — 两条链路共用，改动后双链路各跑回归。',
  },
  {
    key: 'source-only',
    scope: 'source-only',
    scopeColor: 'purple',
    text: 'runtime_census + ontology_audit 门 — case-driven 侧 reuse 产物不重建（策略定义见 run_pipeline.py CASES_ONLY_STAGE_POLICY）。',
  },
  {
    key: 'case-only',
    scope: 'case-only 替代',
    scopeColor: 'orange',
    text: 'case_generator 在 cases-only 模式只加载 DB Library cases 不重新生成（W 语义）。',
  },
];

// Stage names rendered from the imported skip set (keeps the cases-only
// walkthrough in sync with PipelineStageMap automatically).
const SKIP_STAGE_NAMES = CANONICAL_STAGES.filter((s) =>
  CASES_DRIVEN_SKIP_STAGES.has(s.key),
).map((s) => s.name);
const RUN_STAGE_NAMES = CANONICAL_STAGES.filter(
  (s) => !CASES_DRIVEN_SKIP_STAGES.has(s.key),
).map((s) => s.name);

const renderNameList = (names: string[]) =>
  names.map((n, i) => (
    <React.Fragment key={n}>
      {i > 0 && '、'}
      <Text strong style={{ fontSize: 12 }}>
        {n}
      </Text>
    </React.Fragment>
  ));

const CasesDrivenTab: React.FC = () => (
  <Space direction="vertical" size={12} style={{ width: '100%' }}>
    <Alert
      type="info"
      showIcon
      message="Wave-Pipeline 一波流原理（case-driven）"
      description={
        <div style={{ fontSize: 12, lineHeight: 1.8 }}>
          <Paragraph style={{ marginBottom: 6 }}>
            case-driven 模式走 wave-pipeline 一波流：<Text strong>Wave 1 静态扫描</Text> →{' '}
            <Text strong>Wave 3 合并</Text> → <Text strong>Wave 4 case 生成</Text>，
            全程从<Text strong>既有 case 库</Text>（DB Library）驱动，不依赖 SUT 源码重建本体。
          </Paragraph>
          <Paragraph type="secondary" style={{ marginBottom: 0 }}>
            适用场景：项目内已有沉淀的测试用例，只需要补齐语义层并对齐既有链路；
            波次产物可复用，生成速度快于 source-driven 全链路。
          </Paragraph>
        </div>
      }
    />
    <Card size="small" title="cases-only 链路说明（各阶段 reuse / run / advisory / skip）">
      <Paragraph style={{ fontSize: 12, marginBottom: 8 }}>
        <Text strong>skip 阶段（{SKIP_STAGE_NAMES.length} 个）：</Text>
        {renderNameList(SKIP_STAGE_NAMES)}
        。这些阶段依赖源码扫描 / 运行时探测，cases-only 策略下不执行，
        case 侧直接复用既有产物。
      </Paragraph>
      <Paragraph style={{ fontSize: 12, marginBottom: 0 }}>
        <Text strong>run/advisory 阶段（{RUN_STAGE_NAMES.length} 个）：</Text>
        {renderNameList(RUN_STAGE_NAMES)}
        。其中 case_generator 在 cases-only 模式只加载 DB Library cases、
        不重新生成（W 语义）；其余阶段复用（reuse）既有语义产物并按 advisory 语义给出提示，
        不阻断链路。
      </Paragraph>
    </Card>
  </Space>
);

const SourceDrivenTab: React.FC = () => (
  <Space direction="vertical" size={12} style={{ width: '100%' }}>
    <Alert
      type="success"
      showIcon
      message="11/14 阶段全链路原理（source-driven）"
      description={
        <Paragraph style={{ fontSize: 12, marginBottom: 0, lineHeight: 1.8 }}>
          source-driven 模式从 SUT <Text strong>源码 / 运行时探测</Text>出发：
          静态扫描源码（Source Probe）→ 4 层实体分类（Entity Classification）→
          CQ 质量保障（CQ Quality Assurance）→ 运行时 DOM 普查（Runtime Census）→
          重建本体（Semantic Builder / Semantic Finalize）→ 生成 case（Case Generator +
          Supervision Gate）→ 场景覆盖检查 → 校验（Validation / Precheck）→
          入库与后处理（Import &amp; Post-process）→ 模板体积审计（Template Size Budget）。
          本体由源码与运行时证据重建后再生成 case，置信度高于 case-driven。
        </Paragraph>
      }
    />
    <Card size="small" title="全链路阶段清单（与 PipelineStageMap 同源）">
      <List
        size="small"
        dataSource={CANONICAL_STAGES}
        renderItem={(s, idx) => (
          <List.Item style={{ padding: '6px 0' }}>
            <Space size={8} align="baseline" wrap>
              <Text type="secondary" style={{ fontSize: 11, width: 22 }}>
                {idx + 1}.
              </Text>
              <Text strong style={{ fontSize: 12 }}>
                {s.name}
              </Text>
              <Text type="secondary" style={{ fontSize: 11 }}>
                {s.desc}
              </Text>
            </Space>
          </List.Item>
        )}
      />
    </Card>
  </Space>
);

const HarnessPrinciple: React.FC = () => {
  const [searchParams] = useSearchParams();
  // ?mode= selects the initially active tab. Accept both the spec spelling
  // (case-driven) and the EntryMode value used by Harness Console cards
  // (cases-driven); unknown / missing values fall back to cases-driven.
  const modeParam = searchParams.get('mode');
  const defaultTab =
    modeParam === 'source-driven' ? 'source-driven' : 'cases-driven';

  return (
    <div style={{ padding: 16 }}>
      <Card size="small" style={{ marginBottom: 16 }}>
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <Space size={8}>
            <Link to="/harness-console">
              <Button size="small" icon={<ArrowLeftOutlined />}>
                返回 Harness Console
              </Button>
            </Link>
            <Text code style={{ fontSize: 11 }}>
              /harness-principle?mode={modeParam ?? 'cases-driven'}
            </Text>
          </Space>
          <Space size={8} align="center">
            <BookOutlined style={{ color: '#1677ff', fontSize: 20 }} />
            <Title level={4} style={{ margin: 0 }}>
              Harness 原理说明
            </Title>
          </Space>
          <Paragraph type="secondary" style={{ marginBottom: 0, fontSize: 12 }}>
            两种驱动模式（source-driven / case-driven）的流水线原理、阶段差异对比与跨端一致性说明。
          </Paragraph>
        </Space>
      </Card>

      <Card size="small" style={{ marginBottom: 16 }}>
        <Tabs
          defaultActiveKey={defaultTab}
          items={[
            {
              key: 'cases-driven',
              label: 'Case-Driven（既有用例驱动）',
              children: <CasesDrivenTab />,
            },
            {
              key: 'source-driven',
              label: 'Source-Driven（源码驱动）',
              children: <SourceDrivenTab />,
            },
          ]}
        />
      </Card>

      <Card
        size="small"
        title="阶段差异对比表"
        style={{ marginBottom: 16 }}
        extra={
          <Tooltip title="数据来源于 PipelineStageMap.tsx 的 CANONICAL_STAGES + CASES_DRIVEN_SKIP_STAGES，与本页共用同一份常量。">
            <InfoCircleOutlined style={{ color: '#8c8c8c' }} />
          </Tooltip>
        }
      >
        <Table
          dataSource={COMPARISON_ROWS}
          columns={COMPARISON_COLUMNS}
          pagination={false}
          size="small"
          rowKey="key"
          summary={() => (
            <Table.Summary.Row>
              <Table.Summary.Cell index={0} colSpan={3}>
                <Space size={4} align="baseline" wrap>
                  <Text strong style={{ fontSize: 12 }}>
                    跨端对齐说明：
                  </Text>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    前端 skip 集合（4 阶段）映射 CMP 真源 run_pipeline.py{' '}
                    <Text code>CASES_ONLY_STAGE_POLICY</Text>
                    （17 阶段，值域 R/W/A/S）：source_probe / entity_classification /
                    runtime_census 为 R（reuse 产物不重建），cq_quality_assurance 对应
                    stage_1_6_cq_quality_assurance（S）；auto_execute（S）属执行阶段，不在前端
                    probe 阶段表内。集合非逐项相等、语义映射无冲突——CMP 侧由 guard
                    单测锁定，前端单一 import 源，双端各自防漂移。
                  </Text>
                </Space>
              </Table.Summary.Cell>
            </Table.Summary.Row>
          )}
        />
      </Card>

      <Card size="small" title="一致性标注区">
        <List
          size="small"
          dataSource={CONSISTENCY_ITEMS}
          renderItem={(item) => (
            <List.Item style={{ padding: '8px 0' }}>
              <Space size={8} align="baseline" wrap>
                <Tag color={item.scopeColor} style={{ fontSize: 11, margin: 0 }}>
                  {item.scope}
                </Tag>
                <Text style={{ fontSize: 12 }}>{item.text}</Text>
              </Space>
            </List.Item>
          )}
        />
      </Card>
    </div>
  );
};

export default HarnessPrinciple;
