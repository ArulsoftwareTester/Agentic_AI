import React from 'react';
import { Alert, Divider, Modal, Table, Tag, Typography } from 'antd';
import { AppstoreOutlined } from '@ant-design/icons';

const { Paragraph, Text, Title } = Typography;

/**
 * EntityClassificationStandardModal — read-only documentation modal that
 * describes the 4-layer entity classification standard used by the harness
 * to decide whether a discovered entity is a "business" entity (must persist
 * real test data, participates in flows) or a "technical" entity (internal
 * state, helper table, no business meaning).
 *
 * Layered fallback order (later layers override earlier ones):
 *   1. Heuristic Rules         — regex on entity name (auto, no LLM)
 *   2. LLM Semantic             — only for gray-zone entities
 *   3. Project Override         — entity_classification_override.json
 *   4. Persistent Cache         — entity_classification.json
 *
 * Spec: harness-pipeline-deep-audit-and-clean-restart, Task 6.
 */

interface EntityClassificationStandardModalProps {
  open: boolean;
  onClose: () => void;
}

// ─── Layer 1: Heuristic Rules data ───
// Each rule is a regex pattern matched against the entity name (case-sensitive).
// Verdict: "technical" = internal/helper table; "business" = real domain object.

interface HeuristicRule {
  key: string;
  pattern: string;
  verdict: 'technical' | 'business';
  reason: string;
}

const TECHNICAL_RULES: HeuristicRule[] = [
  { key: 't1', pattern: 'Temp', verdict: 'technical', reason: 'Disposable / scratch table — created and dropped within a single test run.' },
  { key: 't2', pattern: 'Map|Mapping', verdict: 'technical', reason: 'Junction / mapping table linking two business entities (M:N resolver).' },
  { key: 't3', pattern: 'Relationship', verdict: 'technical', reason: 'Stores edges between entities; structure, not business data.' },
  { key: 't4', pattern: 'Log', verdict: 'technical', reason: 'Sync / audit log table — append-only, derived from business events.' },
  { key: 't5', pattern: 'Video|Attachment', verdict: 'technical', reason: 'Media storage — binary blobs referenced by business entities.' },
  { key: 't6', pattern: 'CurrentRunning', verdict: 'technical', reason: 'Internal running-state tracker (volatile, run-scoped).' },
  { key: 't7', pattern: 'Mutex|Semaphore', verdict: 'technical', reason: 'Concurrency lock / synchronization primitive.' },
  { key: 't8', pattern: 'Edge', verdict: 'technical', reason: 'Graph edge record — structural, not business.' },
  { key: 't9', pattern: 'ImportHistory', verdict: 'technical', reason: 'Batch tracking for ingestion jobs — operational metadata.' },
  { key: 't10', pattern: 'VariableHistory', verdict: 'technical', reason: 'Audit trail of variable mutations — derived history.' },
];

const BUSINESS_RULES: HeuristicRule[] = [
  { key: 'b1', pattern: 'RunHistory', verdict: 'business', reason: 'Execution history of test runs — first-class domain record.' },
  { key: 'b2', pattern: 'RunResult(?!Video)', verdict: 'business', reason: 'Execution result record (excluding media-bearing Video variants).' },
  { key: 'b3', pattern: 'PreProcess', verdict: 'business', reason: 'Preprocessing configuration — domain-meaningful setup data.' },
  { key: 'b4', pattern: 'Reference', verdict: 'business', reason: 'User-curated reference data set.' },
  { key: 'b5', pattern: 'Variable(?!History)', verdict: 'business', reason: 'User-defined variable (excludes the technical VariableHistory audit trail).' },
  { key: 'b6', pattern: 'Account', verdict: 'business', reason: 'User account — core domain identity.' },
  { key: 'b7', pattern: 'Environment', verdict: 'business', reason: 'Environment configuration — first-class deployment target.' },
];

// ─── Layer 1 table columns ───

const patternColumnRender = (v: string) => (
  <Text code style={{ fontSize: 12 }}>{v}</Text>
);

const verdictColumnRender = (v: 'technical' | 'business') => (
  <Tag color={v === 'technical' ? 'default' : 'blue'}>{v}</Tag>
);

const reasonColumnRender = (v: string) => (
  <Text type="secondary" style={{ fontSize: 12 }}>{v}</Text>
);

const technicalColumns = [
  { title: 'Pattern (regex)', dataIndex: 'pattern', key: 'pattern', render: patternColumnRender },
  { title: 'Verdict', dataIndex: 'verdict', key: 'verdict', width: 110, render: verdictColumnRender },
  { title: 'Reason', dataIndex: 'reason', key: 'reason', render: reasonColumnRender },
];

const businessColumns = [
  { title: 'Pattern (regex)', dataIndex: 'pattern', key: 'pattern', render: patternColumnRender },
  { title: 'Verdict', dataIndex: 'verdict', key: 'verdict', width: 110, render: verdictColumnRender },
  { title: 'Reason', dataIndex: 'reason', key: 'reason', render: reasonColumnRender },
];

/**
 * Read-only documentation modal explaining the 4-layer entity classification
 * standard. Rendered from OntologyBrowser via a trigger button. No data
 * fetching — content is static documentation.
 */
const EntityClassificationStandardModal: React.FC<EntityClassificationStandardModalProps> = ({
  open,
  onClose,
}) => {
  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      width={800}
      title={
        <span>
          <AppstoreOutlined style={{ marginRight: 8 }} />
          Entity Classification Standard
        </span>
      }
    >
      <Paragraph type="secondary" style={{ marginBottom: 16 }}>
        The harness classifies every discovered entity as either <Text strong>business</Text> (real
        domain object — must persist real test data, participates in flows) or{' '}
        <Text strong>technical</Text> (internal/helper table — no business meaning). Classification
        uses a 4-layer fallback chain; later layers override earlier ones.
      </Paragraph>

      {/* ─── Layer 1: Heuristic Rules ─── */}
      <Title level={5} style={{ marginTop: 8 }}>
        Layer 1 · Heuristic Rules
      </Title>
      <Paragraph type="secondary" style={{ fontSize: 13, marginBottom: 12 }}>
        Regex patterns matched against the entity name (case-sensitive). Auto-applied to every
        entity — no LLM call needed. Resolves the majority of entities in &lt;1 ms each.
      </Paragraph>

      <Text strong style={{ display: 'block', marginBottom: 6 }}>
        Technical patterns → technical
      </Text>
      <Table
        size="small"
        columns={technicalColumns}
        dataSource={TECHNICAL_RULES}
        rowKey="key"
        pagination={false}
        style={{ marginBottom: 16 }}
      />

      <Text strong style={{ display: 'block', marginBottom: 6 }}>
        Business patterns → business
      </Text>
      <Table
        size="small"
        columns={businessColumns}
        dataSource={BUSINESS_RULES}
        rowKey="key"
        pagination={false}
      />

      <Divider />

      {/* ─── Layer 2: LLM Semantic Classification ─── */}
      <Title level={5}>
        Layer 2 · LLM Semantic Classification
      </Title>
      <Paragraph style={{ fontSize: 13 }}>
        Handles <Text strong>gray-zone</Text> entities that no heuristic rule matched. The harness
        sends a generic prompt (no project-specific names) to the configured LLM asking it to label
        the entity as <Text code>business</Text> or <Text code>technical</Text> based on the
        entity&rsquo;s name, fields, and observed usage in flows.
      </Paragraph>
      <Alert
        type="warning"
        showIcon
        style={{ marginTop: 8 }}
        message="Safe fallback"
        description={
          <Text style={{ fontSize: 12 }}>
            When the LLM is not configured (no API key, network error, or quota exhausted), the
            entity defaults to <Tag color="blue">business</Tag> to avoid silently dropping real
            domain data. Manual correction is recommended via Layer 3.
          </Text>
        }
      />

      <Divider />

      {/* ─── Layer 3: Project Override ─── */}
      <Title level={5}>
        Layer 3 · Project Override
      </Title>
      <Paragraph style={{ fontSize: 13, marginBottom: 8 }}>
        A per-project JSON file that manually corrects any misclassification produced by Layers 1
        and 2. Highest priority — always wins.
      </Paragraph>
      <Paragraph style={{ margin: 0 }}>
        <Text strong>File name:</Text>
        <Text code>entity_classification_override.json</Text>
      </Paragraph>
      <Paragraph style={{ marginTop: 4, marginBottom: 8 }}>
        <Text strong>Format:</Text>
      </Paragraph>
      <pre
        style={{
          background: '#f5f5f5',
          padding: 12,
          borderRadius: 6,
          fontSize: 12,
          margin: 0,
        }}
      >
{`{
  "RunHistory": "business",
  "VariableHistory": "technical"
}`}
      </pre>
      <Paragraph type="secondary" style={{ fontSize: 12, marginTop: 8, marginBottom: 0 }}>
        Use case: manually fix a classification error (e.g., an entity wrongly labeled technical
        by the LLM that is actually a real business object). Edits take effect on the next pipeline
        run; no code change required.
      </Paragraph>

      <Divider />

      {/* ─── Layer 4: Persistent Cache ─── */}
      <Title level={5}>
        Layer 4 · Persistent Cache
      </Title>
      <Paragraph style={{ fontSize: 13, marginBottom: 8 }}>
        The harness persists every resolved verdict to avoid re-invoking the LLM on subsequent
        runs. The cache file can also be hand-edited as a second manual override channel.
      </Paragraph>
      <Paragraph style={{ margin: 0 }}>
        <Text strong>File name:</Text>
        <Text code>entity_classification.json</Text>
      </Paragraph>
      <Paragraph type="secondary" style={{ fontSize: 12, marginTop: 8, marginBottom: 0 }}>
        Use case: avoid repeated (costly) LLM calls; allow quick manual repair of a misclassified
        entity without touching source code.
      </Paragraph>

      <Divider />

      {/* ─── How to use for a new project ─── */}
      <Title level={5}>
        How to use for a new project
      </Title>
      <ol style={{ paddingLeft: 20, marginBottom: 0, fontSize: 13, lineHeight: 1.8 }}>
        <li>
          <Text strong>Heuristic rules auto-classify most entities.</Text> No setup needed —
          regexes run on every entity name in &lt;1 ms.
        </li>
        <li>
          <Text strong>Gray-zone entities are sent to the LLM</Text> for semantic judgment. If no
          LLM is configured, they default to <Text code>business</Text>.
        </li>
        <li>
          <Text strong>Manually correct errors by editing</Text>{' '}
          <Text code>entity_classification_override.json</Text> (Layer 3) or{' '}
          <Text code>entity_classification.json</Text> (Layer 4) in the project directory.
        </li>
        <li>
          <Text strong>No code changes required.</Text> The 4-layer chain is project-agnostic —
          pointing it at a new project is just a config path switch.
        </li>
      </ol>
    </Modal>
  );
};

export default EntityClassificationStandardModal;
