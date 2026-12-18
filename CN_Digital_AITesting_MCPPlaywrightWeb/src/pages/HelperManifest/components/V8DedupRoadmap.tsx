import React, { useMemo } from 'react';
import {
  Alert,
  Card,
  Col,
  Collapse,
  Progress,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd';
import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  CodeOutlined,
  ExclamationCircleOutlined,
  InfoCircleOutlined,
  PlayCircleOutlined,
  StopOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';

const { Text, Paragraph, Title } = Typography;

/* ============================================================
 * V8DedupRoadmap.tsx — V8 Cross-Project Template Dedup Roadmap
 *
 * Spec: .trae/specs/v8-cross-project-template-dedup/spec.md
 *
 * Displays:
 *   - Baseline vs current duplicate count progress bar
 *   - 6 cluster cards with risk tag + helper count + project list
 *   - Collapsible "OVERRIDDEN Marker Convention" section
 *
 * Data sources:
 *   - 6 cluster definitions: hardcoded from spec.md (manifest doesn't know
 *     cluster boundaries)
 *   - Live duplicate count: queried from helper_manifest.json via the
 *     `manifestStats` prop (passed by parent HelperManifest.tsx)
 * ============================================================ */

// ─── Types ──────────────────────────────────────────────────────

type ClusterStatus = 'TBD' | 'In Progress' | 'Done' | 'Rolled Back';
type RiskLevel = 'LOW' | 'LOW-MEDIUM' | 'MEDIUM' | 'HIGH';

interface ClusterDef {
  id: number;
  name: string;
  risk: RiskLevel;
  helperCount: number;
  projects: string[];
  phase: 'P1' | 'P2' | 'P3';
  status: ClusterStatus;
  dedupedCount?: number;  // when Done, how many were removed
  notes?: string;
}

interface ManifestStats {
  totalHelpers: number;
  totalDuplicates: number;
  baselineDuplicates: number;  // 58 (post-V7 closure)
  overriddenHelpers: number;
}

interface V8DedupRoadmapProps {
  manifestStats: ManifestStats;
}

// ─── Constants ──────────────────────────────────────────────────

const RISK_COLOR: Record<RiskLevel, string> = {
  LOW: 'green',
  'LOW-MEDIUM': 'blue',
  MEDIUM: 'orange',
  HIGH: 'red',
};

const STATUS_COLOR: Record<ClusterStatus, string> = {
  TBD: 'default',
  'In Progress': 'processing',
  Done: 'success',
  'Rolled Back': 'error',
};

const STATUS_ICON: Record<ClusterStatus, React.ReactNode> = {
  TBD: <ClockCircleOutlined />,
  'In Progress': <PlayCircleOutlined />,
  Done: <CheckCircleOutlined />,
  'Rolled Back': <StopOutlined />,
};

// 6 clusters from spec.md "V8 Goal Achievability — Honest Assessment"
const CLUSTERS: ClusterDef[] = [
  {
    id: 3,
    name: 'Ant Design Date Picker',
    risk: 'LOW',
    helperCount: 5,
    projects: ['flow.form', 'oneforma.form'],
    phase: 'P1',
    status: 'TBD',
    notes: '_confirm_ant_picker, _date_input_matches, _fill_ant_date_picker, _navigate_ant_picker_to_date, _normalize_date_string — byte-identical expected',
  },
  {
    id: 5,
    name: 'Modal Template Helpers',
    risk: 'LOW',
    helperCount: 3,
    projects: ['flow', 'intune', 'oneforma', 'ups'],
    phase: 'P1',
    status: 'TBD',
    notes: '_collect_modal_tags, _locate_modal, _locate_modal_button — intune Fluent UI override expected',
  },
  {
    id: 4,
    name: 'Table Template Helpers',
    risk: 'LOW-MEDIUM',
    helperCount: 8,
    projects: ['flow', 'oneforma', 'ups', 'verify_engine'],
    phase: 'P2',
    status: 'TBD',
    notes: '5 table-specific + 3 verify_engine-shared (check for project dups)',
  },
  {
    id: 1,
    name: 'Page-Template Utilities',
    risk: 'LOW',
    helperCount: 19,
    projects: ['flow', 'oneforma', 'ups'],
    phase: 'P2',
    status: 'TBD',
    notes: 'Largest cluster (19 helpers × 3 projects = 57 sites). Most are byte-identical _click_with_spa_wait variants.',
  },
  {
    id: 6,
    name: 'Cross-Cutting State Helpers',
    risk: 'MEDIUM',
    helperCount: 3,
    projects: ['centrifuge_pricing', 'flow', 'intune', 'oneforma', 'ups'],
    phase: 'P3',
    status: 'TBD',
    notes: '_wait_for_content_ready (centrifuge_pricing signature diff), _capture_element_state, _wait_for_toggle_state_change. centrifuge_pricing stays as OVERRIDDEN.',
  },
  {
    id: 2,
    name: 'Form-Template Ant Design',
    risk: 'MEDIUM',
    helperCount: 14,
    projects: ['flow', 'oneforma', 'ups'],
    phase: 'P3',
    status: 'TBD',
    notes: '14+ form helpers. Some need investigation — project-specific modal-aware logic (flow Create Project) stays as OVERRIDDEN.',
  },
];

// OVERRIDDEN marker convention — valid reasons
const VALID_REASONS = [
  { reason: 'Framework difference', example: 'Fluent UI (.ms-Dialog) vs Ant Design (.ant-modal)' },
  { reason: 'Behavioral difference', example: 'oneforma skips URL check; flow uses NVR pattern' },
  { reason: 'Domain-specific aliases', example: 'centrifuge_pricing table action labels' },
  { reason: 'Different return shape', example: 'returns dict {ok,before,after,changed} vs bool' },
  { reason: 'Different signature', example: '1-param (label) vs 5-param (form_type,form,label,placeholder,trail)' },
];

const INVALID_REASONS = [
  { reason: 'Forgot to dedup', why: 'Just delete local definition, use shared' },
  { reason: 'Copy-pasted and didn\'t realize', why: 'Not a real difference — dedup it' },
  { reason: 'Project-specific business logic (but no code diff)', why: 'If no code diff, it\'s a duplicate' },
  { reason: 'Different logging only', why: 'Logging is not a behavioral difference' },
];

// ─── Sub-components ─────────────────────────────────────────────

function ClusterCard({ cluster }: { cluster: ClusterDef }) {
  return (
    <Card
      size="small"
      style={{ height: '100%' }}
      title={
        <Space size={6}>
          <Tag color={RISK_COLOR[cluster.risk]}>Cluster {cluster.id}</Tag>
          <Text strong>{cluster.name}</Text>
        </Space>
      }
      extra={
        <Tooltip title={`Status: ${cluster.status}`}>
          <Tag color={STATUS_COLOR[cluster.status]} icon={STATUS_ICON[cluster.status]}>
            {cluster.status}
          </Tag>
        </Tooltip>
      }
    >
      <Paragraph style={{ marginBottom: 8 }}>
        <Text type="secondary">Risk:</Text>{' '}
        <Tag color={RISK_COLOR[cluster.risk]}>{cluster.risk}</Tag>
        <Text type="secondary"> Phase:</Text>{' '}
        <Tag>{cluster.phase}</Tag>
      </Paragraph>
      <Paragraph style={{ marginBottom: 8 }}>
        <Text type="secondary">Helpers:</Text>{' '}
        <Tag color="purple">{cluster.helperCount}</Tag>
      </Paragraph>
      <Paragraph style={{ marginBottom: 8 }}>
        <Text type="secondary">Projects:</Text>
      </Paragraph>
      <div style={{ marginBottom: 8 }}>
        {cluster.projects.map((p) => (
          <Tag key={p} color="cyan" style={{ marginBottom: 4, fontFamily: 'monospace' }}>
            {p}
          </Tag>
        ))}
      </div>
      {cluster.notes && (
        <Paragraph style={{ marginBottom: 0, fontSize: 12, color: '#888' }}>
          <InfoCircleOutlined /> {cluster.notes}
        </Paragraph>
      )}
    </Card>
  );
}

function OverriddenConventionSection() {
  return (
    <Collapse
      defaultActiveKey={[]}
      style={{ marginTop: 16 }}
      items={[
        {
          key: 'overridden',
          label: (
            <Space>
              <CodeOutlined />
              <Text strong>OVERRIDDEN Marker Convention (V8)</Text>
              <Tag color="orange">5 valid reasons</Tag>
              <Tag color="red">4 invalid reasons</Tag>
            </Space>
          ),
          children: (
            <div>
              <Paragraph>
                <Text strong>Format:</Text>
              </Paragraph>
              <pre style={{
                background: '#f5f5f5',
                padding: 12,
                borderRadius: 4,
                fontSize: 12,
                fontFamily: 'monospace',
              }}>
{`# OVERRIDDEN[(scope-tag)]: <one-line rationale>
#
# [optional multi-line explanation — must stay within 5 lines of def]
async def _click_with_spa_wait(el, wait_navigation=False):
    ...`}
              </pre>
              <Alert
                type="warning"
                showIcon
                message="Scanner limitation"
                description="Manifest scanner looks for `OVERRIDDEN` keyword within 5 lines ABOVE def/async def. Multi-line rationale must stay within 5 lines, or the marker is missed and the helper is incorrectly counted as a true duplicate."
                style={{ marginTop: 12 }}
              />
              <Title level={5} style={{ marginTop: 16 }}>Valid reasons (rationale MUST cite one of these)</Title>
              <Table
                size="small"
                pagination={false}
                dataSource={VALID_REASONS}
                rowKey="reason"
                columns={[
                  { title: 'Reason', dataIndex: 'reason', key: 'reason', width: 200 },
                  { title: 'Example', dataIndex: 'example', key: 'example' },
                ]}
              />
              <Title level={5} style={{ marginTop: 16 }}>INVALID reasons (must dedup — delete local definition)</Title>
              <Table
                size="small"
                pagination={false}
                dataSource={INVALID_REASONS}
                rowKey="reason"
                columns={[
                  { title: 'Invalid Reason', dataIndex: 'reason', key: 'reason', width: 280 },
                  { title: 'Why invalid', dataIndex: 'why', key: 'why' },
                ]}
              />
            </div>
          ),
        },
      ]}
    />
  );
}

// ─── Main component ─────────────────────────────────────────────

const V8DedupRoadmap: React.FC<V8DedupRoadmapProps> = ({ manifestStats }) => {
  const progressPercent = useMemo(() => {
    if (manifestStats.baselineDuplicates === 0) return 0;
    const removed = manifestStats.baselineDuplicates - manifestStats.totalDuplicates;
    return Math.max(0, Math.min(100, Math.round((removed / manifestStats.baselineDuplicates) * 100)));
  }, [manifestStats]);

  return (
    <Card
      size="small"
      style={{ marginBottom: 16, borderLeft: '3px solid #722ed1' }}
      title={
        <Space>
          <ThunderboltOutlined style={{ color: '#722ed1' }} />
          <Text strong>V8 Cross-Project Template Dedup Roadmap</Text>
          <Tag color="purple">6 clusters</Tag>
        </Space>
      }
      extra={
        <Tooltip title="Spec: .trae/specs/v8-cross-project-template-dedup/spec.md">
          <Tag icon={<InfoCircleOutlined />} color="default">spec</Tag>
        </Tooltip>
      }
    >
      {/* Progress bar */}
      <Row gutter={16} align="middle" style={{ marginBottom: 16 }}>
        <Col flex="auto">
          <Progress
            percent={progressPercent}
            status={progressPercent === 100 ? 'success' : 'active'}
            format={() =>
              `${manifestStats.baselineDuplicates - manifestStats.totalDuplicates} / ${manifestStats.baselineDuplicates} duplicates removed`
            }
          />
        </Col>
      </Row>

      {/* Stats row */}
      <Row gutter={12} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Statistic
            title="Baseline (post-V7)"
            value={manifestStats.baselineDuplicates}
            prefix={<ClockCircleOutlined />}
          />
        </Col>
        <Col span={6}>
          <Statistic
            title="Current duplicates"
            value={manifestStats.totalDuplicates}
            valueStyle={{
              color: manifestStats.totalDuplicates < manifestStats.baselineDuplicates ? '#52c41a' : '#faad14',
            }}
            prefix={<ExclamationCircleOutlined />}
          />
        </Col>
        <Col span={6}>
          <Statistic
            title="Total helpers"
            value={manifestStats.totalHelpers}
            prefix={<CodeOutlined />}
          />
        </Col>
        <Col span={6}>
          <Statistic
            title="OVERRIDDEN markers"
            value={manifestStats.overriddenHelpers}
            prefix={<CheckCircleOutlined />}
          />
        </Col>
      </Row>

      <Alert
        type="info"
        showIcon
        message="V8 is dedup, not reuse"
        description="V8 only removes unintentional duplicates (no # OVERRIDDEN marker). Cross-project reuse is tracked separately in a future v7 phase. See spec.md 'Relationship to Prior Work'."
        style={{ marginBottom: 16 }}
      />

      {/* 6 cluster cards */}
      <Row gutter={[12, 12]}>
        {CLUSTERS.map((c) => (
          <Col key={c.id} xs={24} sm={12} md={8} lg={8} xl={4}>
            <ClusterCard cluster={c} />
          </Col>
        ))}
      </Row>

      {/* OVERRIDDEN convention collapsible */}
      <OverriddenConventionSection />
    </Card>
  );
};

export default V8DedupRoadmap;
