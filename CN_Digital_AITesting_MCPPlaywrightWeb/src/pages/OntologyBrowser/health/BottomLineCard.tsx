/**
 * BottomLineCard — the "is the ontology good?" answer at the top of the
 * Ontology Health tab. Reads the frozen BOTTOM_LINE batch snapshot from
 * ./evidenceSnapshot.ts (evidence class 2) and renders one plain-language
 * verdict: how many generated cases run green, where the failures come from,
 * and the one number to remember. Display only — no runtime computation.
 */
import React from 'react';
import { Card, Space, Tag, Typography } from 'antd';
import { CheckCircleOutlined } from '@ant-design/icons';
import { BOTTOM_LINE } from './evidenceSnapshot';

const { Text } = Typography;

interface FailureRow {
  lead: string;
  count: number;
  pct: string;
  detail: string;
}

const FAILURE_ROWS: FailureRow[] = [
  {
    lead: 'Generation-stage step design',
    count: BOTTOM_LINE.attrGeneration,
    pct: '43%',
    detail:
      'Precondition-blind clicks (button DISABLED), modal-verify design, empty date values, guard-screen asserts. Fix the case generator, not the ontology.',
  },
  {
    lead: 'Element / column resolution',
    count: BOTTOM_LINE.attrElement,
    pct: '38%',
    detail:
      'Dominated by admin-page table columns (RolesView, UsersView, RfpAnalyzerPage). This is the ontology\'s direct responsibility: re-census those pages and heal or extend the registry.',
  },
  {
    lead: 'Verify expectations',
    count: BOTTOM_LINE.attrVerify,
    pct: '12%',
    detail: 'Assertion data/format mismatches.',
  },
  {
    lead: 'Unclassified',
    count: BOTTOM_LINE.attrUnclassified,
    pct: '7%',
    detail: '',
  },
];

const BottomLineCard: React.FC = () => (
  <Card
    size="small"
    style={{ marginBottom: 16 }}
    title={
      <Space>
        <CheckCircleOutlined />
        <span>Bottom line — is the ontology working?</span>
      </Space>
    }
  >
    <div style={{ marginBottom: 12 }}>
      <Text strong style={{ fontSize: 15 }}>
        Usable today: {BOTTOM_LINE.passedCases} / {BOTTOM_LINE.totalCases} generated cases run
        green end-to-end ({BOTTOM_LINE.passRate}%).
      </Text>
      <br />
      <Text type="secondary" style={{ fontSize: 12 }}>
        Fresh evidence: batch {BOTTOM_LINE.batchId} reran the {BOTTOM_LINE.freshPool} hardest cases
        (51 previously failed + 32 never run): {BOTTOM_LINE.freshPassed} passed,{' '}
        {BOTTOM_LINE.freshFailed} failed.
      </Text>
    </div>

    <Text strong style={{ display: 'block', marginBottom: 4, fontSize: 13 }}>
      Where the {BOTTOM_LINE.freshFailed} failures come from
    </Text>
    <ul style={{ margin: '0 0 12px', paddingLeft: 20, fontSize: 12 }}>
      {FAILURE_ROWS.map((row) => (
        <li key={row.lead} style={{ marginBottom: 4 }}>
          <Text strong style={{ fontSize: 12 }}>{row.lead}</Text> — {row.count}{' '}
          <Text type="secondary" style={{ fontSize: 12 }}>({row.pct})</Text>
          {row.detail && (
            <>
              : <Text type="secondary" style={{ fontSize: 12 }}>{row.detail}</Text>
            </>
          )}
        </li>
      ))}
    </ul>

    <Tag color="blue" style={{ fontSize: 12, whiteSpace: 'normal', lineHeight: 1.6, padding: '4px 8px' }}>
      If you read one number: 72% of what the ontology generates actually runs. The element
      skeleton works; admin-page table-column coverage is the biggest measurable gap.
    </Tag>
  </Card>
);

export default BottomLineCard;
