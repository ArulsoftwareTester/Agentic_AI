/**
 * PermissionMatrixTab — the "Write Permissions" tab (permission-matrix
 * Phase P0 read-only display, upgraded to the v2 role matrix by
 * role-aware-case-execution-matrix-v2 §6).
 *
 * Three blocks, CqInventory-aligned presentation (small cards + small tables +
 * blue CQ-ID tags + labels):
 *   1. Role × Page matrix (v2) — rows = pages, columns = default test account
 *      (v1 pages view) + evidence-backed roles (role_capabilities cells);
 *      cell = five-state badge + click-to-expand evidence popover +
 *      pending-confirmation marker; pages in needs_role_evidence render a
 *      "Needs evidence" chip deep-linking role-permission-triage.
 *   2. Page × state × evidence table (v1 default-account view) — one row per
 *      matrix page; expanding a row reveals the probe evidence.
 *   3. CQ-style permission questions — one capability question per write
 *      surface (perm-cq-{n} / domain="permission" / question / page / verdict
 *      / evidence), answers straight from the matrix cells. Unknown pages show
 *      "Not probed yet — Phase P1 pending".
 */
import React from 'react';
import { Alert, Card, Empty, Popover, Space, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type {
  NeedsRoleEvidenceEntry,
  RoleCapabilityCell,
  WritePermissionPage,
  WritePermissions,
} from '@/api/ontology';
import { buildPermissionCqs, type PermissionCq } from './permissionUtils';
import {
  FlowVerdictBadge,
  PermissionBadgeWithEvidence,
  PermissionStateBadge,
} from './PermissionBadge';

const { Text } = Typography;

/** Triager deep-link: copyable invocation hint for the forensics skill. */
const NeedsEvidenceChip: React.FC<{ entry: NeedsRoleEvidenceEntry }> = ({ entry }) => {
  const action = String(entry.action || '').trim();
  const triage = `role-permission-triage page=${entry.page}${action ? ` action=${action}` : ''}`;
  return (
    <Popover
      title="Needs Role Evidence"
      trigger="click"
      content={
        <div style={{ maxWidth: 380 }}>
          <Space direction="vertical" size={4}>
            {action && (
              <Text style={{ fontSize: 12 }}>
                Action: <Text code style={{ fontSize: 11 }}>{action}</Text>
              </Text>
            )}
            <Text type="secondary" style={{ fontSize: 12 }}>
              Reason: {entry.reason}
            </Text>
            {(entry.first_seen || entry.last_seen) && (
              <Text type="secondary" style={{ fontSize: 12 }}>
                First/Last seen: <Text code style={{ fontSize: 11 }}>
                  {entry.first_seen || '—'} / {entry.last_seen || '—'}
                </Text>
              </Text>
            )}
            <Text style={{ fontSize: 12 }} copyable={{ text: triage }}>
              Forensics deep-link: <Text code style={{ fontSize: 11 }}>{triage}</Text>
            </Text>
            <Text type="secondary" style={{ fontSize: 11 }}>
              Run the triage skill with the hint above; once the minimal role is
              confirmed and backfilled into role_capabilities, this chip
              disappears automatically.
            </Text>
          </Space>
        </div>
      }
    >
      <Tag color="gold" style={{ fontSize: 11, cursor: 'pointer' }}>
        ⏳ Needs evidence
      </Tag>
    </Popover>
  );
};

interface RoleMatrixRow {
  page: string;
  default_state?: string;
  default_evidence?: WritePermissionPage['evidence'];
  cells: Record<string, RoleCapabilityCell | undefined>;
  needs?: NeedsRoleEvidenceEntry;
}

const PAGE_COLUMNS: ColumnsType<WritePermissionPage> = [
  {
    title: 'Page',
    dataIndex: 'page',
    key: 'page',
    render: (v: string) => <Text strong>{v}</Text>,
  },
  {
    title: 'State',
    dataIndex: 'state',
    key: 'state',
    width: 190,
    render: (v: string) => <PermissionStateBadge state={v} />,
  },
  {
    title: 'Evidence Artifact',
    key: 'artifact',
    ellipsis: true,
    render: (_: unknown, record: WritePermissionPage) => {
      const artifact = String(record.evidence?.artifact || '').trim();
      return artifact ? (
        <Text code style={{ fontSize: 11 }}>{artifact}</Text>
      ) : (
        <Text type="secondary">—</Text>
      );
    },
  },
  {
    title: 'Probed At',
    key: 'timestamp',
    width: 190,
    render: (_: unknown, record: WritePermissionPage) => {
      const ts = String(record.evidence?.timestamp || '').trim();
      return ts ? (
        <Text code style={{ fontSize: 11 }}>{ts}</Text>
      ) : (
        <Text type="secondary">—</Text>
      );
    },
  },
];

const CQ_COLUMNS: ColumnsType<PermissionCq> = [
  {
    title: 'CQ ID',
    dataIndex: 'cq_id',
    key: 'cq_id',
    width: 110,
    render: (v: string) => <Tag color="blue">{v}</Tag>,
  },
  {
    title: 'Question',
    key: 'question',
    render: (_: unknown, record: PermissionCq) => (
      <div>
        <Text strong>{record.question}</Text>
        <br />
        <Text type="secondary" style={{ fontSize: 12 }}>{record.question_zh}</Text>
      </div>
    ),
  },
  {
    title: 'Page',
    dataIndex: 'page',
    key: 'page',
    width: 150,
    render: (v: string) => <Text code>{v}</Text>,
  },
  {
    title: 'Verdict',
    dataIndex: 'verdict',
    key: 'verdict',
    width: 170,
    render: (v: string) => <FlowVerdictBadge verdict={v} />,
  },
  {
    title: 'Answer',
    dataIndex: 'answer',
    key: 'answer',
    render: (v: string, record: PermissionCq) =>
      record.verdict === 'unknown' ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          Not probed yet — Phase P1 pending
        </Text>
      ) : (
        <Text style={{ fontSize: 12 }}>{v}</Text>
      ),
  },
  {
    title: 'Evidence',
    key: 'evidence',
    width: 220,
    ellipsis: true,
    render: (_: unknown, record: PermissionCq) => {
      const artifact = String(record.evidence?.artifact || '').trim();
      return artifact ? (
        <Text code style={{ fontSize: 11 }}>{artifact}</Text>
      ) : (
        <Text type="secondary">—</Text>
      );
    },
  },
];

const PermissionMatrixTab: React.FC<{ writePermissions?: WritePermissions | null }> = ({
  writePermissions,
}) => {
  if (!writePermissions) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description="No write-permission matrix mounted for this project."
      />
    );
  }

  const pages = writePermissions.pages || [];
  const cqs = buildPermissionCqs(writePermissions);
  const accounts = Object.keys(writePermissions.accounts || {});
  const roleCells = writePermissions.role_capabilities || [];
  const needsEntries = writePermissions.needs_role_evidence || [];

  // ── v2 role-matrix assembly ────────────────────────────────────────────
  const roles = Array.from(new Set(roleCells.map((c) => c.role))).sort();
  const cellIndex = new Map<string, RoleCapabilityCell>();
  roleCells.forEach((c) => cellIndex.set(`${c.page}|${c.role}`, c));
  const needsIndex = new Map<string, NeedsRoleEvidenceEntry>();
  needsEntries.forEach((e) => needsIndex.set(e.page, e));
  const pageNames = Array.from(
    new Set<string>([
      ...pages.map((p) => p.page),
      ...roleCells.map((c) => c.page),
      ...needsEntries.map((e) => e.page),
    ]),
  ).sort();
  const defaultByPage = new Map<string, WritePermissionPage>();
  pages.forEach((p) => defaultByPage.set(p.page, p));
  const matrixRows: RoleMatrixRow[] = pageNames.map((page) => {
    const def = defaultByPage.get(page);
    const cells: RoleMatrixRow['cells'] = {};
    roles.forEach((r) => {
      cells[r] = cellIndex.get(`${page}|${r}`);
    });
    return {
      page,
      default_state: def?.state,
      default_evidence: def?.evidence,
      cells,
      needs: needsIndex.get(page),
    };
  });
  const roleColumns: ColumnsType<RoleMatrixRow> = roles.map((role) => ({
    title: (
      <Space size={4}>
        <Text strong style={{ fontSize: 12 }}>{role}</Text>
      </Space>
    ),
    key: `role-${role}`,
    width: 170,
    render: (_: unknown, record: RoleMatrixRow) => {
      const cell = record.cells[role];
      if (!cell) {
        return <Text type="secondary" style={{ fontSize: 11 }}>—</Text>;
      }
      return (
        <Space size={4} wrap>
          <PermissionBadgeWithEvidence
            state={cell.capability}
            evidence={cell.evidence}
            pageName={`${role} × ${record.page}`}
          />
          {cell.pending_confirmation && (
            <Tag color="orange" style={{ fontSize: 10 }}>
              Pending
            </Tag>
          )}
        </Space>
      );
    },
  }));
  const matrixColumns: ColumnsType<RoleMatrixRow> = [
    {
      title: 'Page',
      dataIndex: 'page',
      key: 'page',
      width: 180,
      fixed: 'left',
      render: (v: string) => <Text strong>{v}</Text>,
    },
    {
      title: 'Default',
      key: 'default',
      width: 170,
      render: (_: unknown, record: RoleMatrixRow) =>
        record.default_state ? (
          <PermissionBadgeWithEvidence
            state={record.default_state}
            evidence={record.default_evidence}
            pageName={record.page}
          />
        ) : (
          <Text type="secondary" style={{ fontSize: 11 }}>—</Text>
        ),
    },
    ...roleColumns,
    {
      title: 'Pending Evidence',
      key: 'needs',
      width: 170,
      render: (_: unknown, record: RoleMatrixRow) =>
        record.needs ? <NeedsEvidenceChip entry={record.needs} /> : (
          <Text type="secondary" style={{ fontSize: 11 }}>—</Text>
        ),
    },
  ];

  return (
    <div>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="Write Permission Matrix — role × page view (v2)"
        description="Rows = pages, columns = the default test account plus evidence-backed privileged roles; click a cell badge to inspect its probe/forensics evidence. Wall-only pages render a pending-evidence chip that deep-links the role-permission-triage skill. The matrix is written back by probes/forensics, not editable here."
      />

      <Card
        size="small"
        title={`Role × Page Matrix (${pageNames.length} pages × ${roles.length + 1} accounts)`}
        style={{ marginBottom: 16 }}
        extra={
          <Space size={4} wrap>
            {accounts.length > 0 && (
              <Tag color="purple">Accounts: {accounts.length}</Tag>
            )}
            {needsEntries.length > 0 && (
              <Tag color="gold">Needs evidence: {needsEntries.length}</Tag>
            )}
          </Space>
        }
      >
        {pageNames.length > 0 ? (
          <Table
            size="small"
            columns={matrixColumns}
            dataSource={matrixRows}
            rowKey={(r) => r.page}
            pagination={false}
            scroll={{ x: 'max-content' }}
          />
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No matrix pages." />
        )}
      </Card>

      <Card
        size="small"
        title={`Default-Account Detail — Page × State × Evidence (${pages.length})`}
        style={{ marginBottom: 16 }}
        extra={
          accounts.length > 0 ? (
            <Tag color="purple">Accounts: {accounts.length}</Tag>
          ) : undefined
        }
      >
        {pages.length > 0 ? (
          <Table
            size="small"
            columns={PAGE_COLUMNS}
            dataSource={pages}
            rowKey={(r) => r.page}
            pagination={{ pageSize: 20, showSizeChanger: true }}
            scroll={{ x: 'max-content' }}
            expandable={{
              rowExpandable: (record) => !!String(record.evidence?.notes || '').trim(),
              expandedRowRender: (record) => (
                <Space direction="vertical" size={2}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    Notes: {String(record.evidence?.notes || '—')}
                  </Text>
                </Space>
              ),
            }}
          />
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No matrix pages." />
        )}
      </Card>

      <Card size="small" title={`Permission CQs (${cqs.length})`}>
        {cqs.length > 0 ? (
          <Table
            size="small"
            columns={CQ_COLUMNS}
            dataSource={cqs}
            rowKey={(r) => r.cq_id}
            pagination={{ pageSize: 20, showSizeChanger: true }}
            scroll={{ x: 'max-content' }}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No write actions derivable from flows — no permission questions."
          />
        )}
      </Card>
    </div>
  );
};

export default PermissionMatrixTab;
