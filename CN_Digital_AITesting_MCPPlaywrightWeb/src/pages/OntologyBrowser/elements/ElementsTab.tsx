import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Empty,
  Space,
  Spin,
  Table,
  Tag,
  Timeline,
  Tooltip,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import { readHarnessArtifact } from '@/api/projectApi';

const { Text } = Typography;

/**
 * ElementsTab — element-level ontology browser (spec:
 * reflect-ontology-ai-first-dimensions Task 3.2).
 *
 * Renders the project's element registry (element_registry.json — the
 * "skeleton" layer produced by source_probe + runtime_census) as a single
 * table grouped by element_type (button / table_column / form_field /
 * search_input).
 *
 * Data source (Task 3.1, DB-first): reuses the EXISTING channel
 *   GET /api/harness-artifact/read?project={slug}&artifact=element_registry.json&full=1
 * served by the MCP server (port 8002, CMP main.py). That endpoint already
 * reads DB-first (HarnessCanonicalFileEntity mirror via the C# backend) and
 * falls back to the local notes/{project}/harness/ file. `full=1` opts out of
 * the 50KB preview truncation (the registry is ~113KB; 10MB ceiling applies).
 * Frontend wrapper: readHarnessArtifact() in src/api/projectApi.ts. Zero new
 * backend code — the same channel is shared with the Ontology Health tab.
 *
 * Census visibility: per-page visible_ratio comes cheaply from the SAME
 * endpoint reading census_reliability_report.json (produced by the
 * census-reliability-audit skill). When the artifact is absent the badge
 * degrades to a neutral placeholder — no new census infrastructure here.
 *
 * Embedded mode: receives the parent OntologyBrowser's project name as a
 * prop and refetches whenever it changes (same pattern as CqInventory).
 */

// ─── Registry entry types (typed locally — only the fields this tab uses;
// the on-disk element_registry.json entry carries a 27-field schema). ──────

export interface ElementValidator {
  rule?: string;
  value?: string;
  message?: string;
  source?: string;
}

export interface LabelDriftEvent {
  from?: string;
  to?: string;
  at?: string;
  source?: string;
}

export interface ElementRegistryEntry {
  element_id: string;
  page: string;
  element_type: string;
  label: string;
  validators?: ElementValidator[];
  label_drift_history?: LabelDriftEvent[];
  last_seen_census?: string;
}

/** One per-page census visibility entry (census_reliability_report.json pages{}). */
interface PageCensusInfo {
  probed?: number;
  visible?: number;
  visible_ratio?: number;
  unreliable?: boolean;
  guarded?: boolean;
}

/** GET /api/harness-artifact/read response envelope (MCP server, port 8002). */
interface HarnessArtifactPayload {
  project?: string;
  artifact?: string;
  content?: unknown;
  /** "db" (HarnessCanonicalFileEntity mirror) | "local" (notes file cache). */
  source?: string;
  truncated?: boolean;
  size_bytes?: number;
}

// Group rows (element_type headers) + element rows share one dataSource —
// the AntD grouped-table pattern (group row spans all columns via colSpan).
type TableRow =
  | { kind: 'group'; rowKey: string; elementType: string; count: number }
  | ({ kind: 'element'; rowKey: string } & ElementRegistryEntry);

// Fixed display order (spec Task 1.1 distribution), unknown types appended.
const TYPE_ORDER = ['button', 'table_column', 'form_field', 'search_input'];
const TYPE_COLORS: Record<string, string> = {
  button: 'blue',
  table_column: 'purple',
  form_field: 'green',
  search_input: 'cyan',
};

const COLUMN_SPAN = 6;

// Constraints empty state — exact copy per spec Task 3.2.
const CONSTRAINTS_EMPTY_EN = 'Constraints not yet collected — see Ontology Health → backlog P0-1';

/** Compact deterministic timestamp display: "2026-09-18 22:09" from ISO. */
const formatTs = (iso?: string): string => {
  if (!iso) return '';
  return /^\d{4}-\d{2}-\d{2}T/.test(iso) ? iso.slice(0, 16).replace('T', ' ') : iso;
};

const ElementsTab: React.FC<{ project: string }> = ({ project }) => {
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [elements, setElements] = useState<ElementRegistryEntry[]>([]);
  /** Artifact channel source reported by the backend ("db" | "local" | ''). */
  const [artifactSource, setArtifactSource] = useState('');
  const [truncated, setTruncated] = useState(false);
  /** page → census info; null = census artifact unavailable (placeholder badge). */
  const [pageCensus, setPageCensus] = useState<Record<string, PageCensusInfo> | null>(null);

  // ─── Load the element registry (404 = not generated yet → empty state) ──
  const load = useCallback(async (projectName: string) => {
    if (!projectName) return;
    setLoading(true);
    setErrorMsg('');
    try {
      const res: any = await readHarnessArtifact(projectName, 'element_registry.json', {
        full: true,
      });
      const payload = (res?.data ?? res) as HarnessArtifactPayload;
      const content = payload?.content;
      setElements(Array.isArray(content) ? (content as ElementRegistryEntry[]) : []);
      setArtifactSource(String(payload?.source || ''));
      setTruncated(Boolean(payload?.truncated));
    } catch (err: any) {
      if (err?.response?.status === 404) {
        // Expected state — registry pipeline stage has not run for this project.
        // Renders the same empty state as an empty registry.
        setElements([]);
      } else {
        setErrorMsg(err?.message || String(err));
        setElements([]);
      }
      setArtifactSource('');
      setTruncated(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(project);
  }, [project, load]);

  // ─── Census per-page visibility — best-effort, must never fail the tab ──
  useEffect(() => {
    if (!project) return;
    let cancelled = false;
    (async () => {
      try {
        const res: any = await readHarnessArtifact(project, 'census_reliability_report.json');
        const payload = (res?.data ?? res) as HarnessArtifactPayload;
        const pages = (payload?.content as { pages?: unknown })?.pages;
        if (!cancelled) {
          setPageCensus(pages && typeof pages === 'object' ? (pages as Record<string, PageCensusInfo>) : null);
        }
      } catch {
        // Census artifact not generated for this project — placeholder badge.
        if (!cancelled) setPageCensus(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [project]);

  // ─── Grouped rows: one group header row per element_type ────────────────
  const rows: TableRow[] = useMemo(() => {
    const byType = new Map<string, ElementRegistryEntry[]>();
    for (const e of elements) {
      const t = e.element_type || 'other';
      const bucket = byType.get(t);
      if (bucket) bucket.push(e);
      else byType.set(t, [e]);
    }
    const types = [
      ...TYPE_ORDER.filter((t) => byType.has(t)),
      ...[...byType.keys()].filter((t) => !TYPE_ORDER.includes(t)).sort(),
    ];
    const result: TableRow[] = [];
    for (const t of types) {
      const items = byType.get(t)!;
      result.push({ kind: 'group', rowKey: `group-${t}`, elementType: t, count: items.length });
      for (const e of items) {
        result.push({ kind: 'element', rowKey: e.element_id, ...e });
      }
    }
    return result;
  }, [elements]);

  const renderDriftTimeline = (record: Extract<TableRow, { kind: 'element' }>) => (
    <Timeline
      items={(record.label_drift_history || []).map((h, i) => ({
        key: i,
        color: 'orange',
        children: (
          <Space direction="vertical" size={0}>
            <Text style={{ fontSize: 12 }}>
              <Text delete type="secondary">
                {h.from || '—'}
              </Text>
              {' → '}
              <Text strong>{h.to || '—'}</Text>
            </Text>
            <Text type="secondary" style={{ fontSize: 11 }}>
              {formatTs(h.at)}
              {h.source ? ` · ${h.source}` : ''}
            </Text>
          </Space>
        ),
      }))}
    />
  );

  const columns: ColumnsType<TableRow> = [
    {
      title: 'Element ID',
      dataIndex: 'element_id',
      key: 'element_id',
      width: 200,
      onCell: (record) => (record.kind === 'group' ? { colSpan: COLUMN_SPAN } : {}),
      render: (_: unknown, record) => {
        if (record.kind === 'group') {
          return (
            <Space size={8}>
              <Tag color={TYPE_COLORS[record.elementType] || 'default'} style={{ fontSize: 11 }}>
                {record.elementType}
              </Tag>
              <Text strong style={{ fontSize: 12 }}>
                {record.count} element(s)
              </Text>
            </Space>
          );
        }
        return <Text code style={{ fontSize: 11 }}>{record.element_id}</Text>;
      },
    },
    {
      title: 'Label',
      dataIndex: 'label',
      key: 'label',
      onCell: (record) => (record.kind === 'group' ? { colSpan: 0 } : {}),
      render: (v: string) => <Text strong>{v || '—'}</Text>,
    },
    {
      title: 'Page',
      dataIndex: 'page',
      key: 'page',
      width: 170,
      onCell: (record) => (record.kind === 'group' ? { colSpan: 0 } : {}),
      render: (v: string) =>
        v ? <Text code style={{ fontSize: 11 }}>{v}</Text> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Constraints',
      dataIndex: 'validators',
      key: 'constraints',
      width: 300,
      onCell: (record) => (record.kind === 'group' ? { colSpan: 0 } : {}),
      render: (_: unknown, record) => {
        if (record.kind === 'group') return null;
        const validators = record.validators || [];
        if (validators.length === 0) {
          return (
            <Text type="secondary" style={{ fontSize: 11 }}>
              {CONSTRAINTS_EMPTY_EN}
            </Text>
          );
        }
        return (
          <Space size={[4, 4]} wrap>
            {validators.map((v, i) => (
              <Tooltip key={i} title={v.message || undefined}>
                <Tag color="gold" style={{ fontSize: 11 }}>
                  {v.rule || 'constraint'}
                  {v.value ? `: ${v.value}` : ''}
                  {v.source ? ` · ${v.source}` : ''}
                </Tag>
              </Tooltip>
            ))}
          </Space>
        );
      },
    },
    {
      title: 'Label Drift',
      dataIndex: 'label_drift_history',
      key: 'label_drift_history',
      width: 100,
      onCell: (record) => (record.kind === 'group' ? { colSpan: 0 } : {}),
      render: (_: unknown, record) => {
        if (record.kind === 'group') return null;
        const n = record.label_drift_history?.length || 0;
        return n > 0 ? (
          <Tag color="orange" style={{ fontSize: 11 }}>
            {n} drift
          </Tag>
        ) : (
          <Text type="secondary">—</Text>
        );
      },
    },
    {
      title: 'Census Visibility',
      dataIndex: 'page',
      key: 'census',
      width: 140,
      onCell: (record) => (record.kind === 'group' ? { colSpan: 0 } : {}),
      render: (_: unknown, record) => {
        if (record.kind === 'group') return null;
        const info = pageCensus?.[record.page];
        if (!info) {
          return (
            <Tooltip title="Awaiting census data">
              <Tag style={{ fontSize: 11 }}>n/a</Tag>
            </Tooltip>
          );
        }
        const pct = Math.round((info.visible_ratio ?? 0) * 100);
        const color = info.unreliable || pct < 20 ? 'red' : pct < 80 ? 'orange' : 'green';
        return (
          <Tooltip
            title={`Page visibility: ${info.visible ?? '?'} / ${info.probed ?? '?'} probed${info.guarded ? ' · guarded' : ''}`}
          >
            <Tag color={color} style={{ fontSize: 11 }}>
              {pct}%
            </Tag>
          </Tooltip>
        );
      },
    },
  ];

  const hasData = elements.length > 0;

  return (
    <div>
      {/* Compact explainer — what the element registry does for the ontology. */}
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="What elements do for the ontology"
        description={
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, color: 'rgba(0, 0, 0, 0.65)' }}>
            <li>
              <Text strong style={{ fontSize: 12 }}>Generation:</Text> the case generator resolves
              step targets from registry labels/locators, so generated steps reference real
              elements instead of hallucinated ones.
            </li>
            <li>
              <Text strong style={{ fontSize: 12 }}>Execution:</Text> each step resolves its
              element by recorded locator + container anchor; verification asserts the on-screen
              label against the registry.
            </li>
            <li>
              <Text strong style={{ fontSize: 12 }}>Quality gate:</Text> steps pointing at unknown
              elements are rejected before burning a run (this feeds the hallucinated-element-rate
              metric).
            </li>
            <li>
              <Text strong style={{ fontSize: 12 }}>Drift healing:</Text> consistent live evidence
              (census + live probe) writes the new label back into the registry and records
              label_drift_history; structural changes wait for human decision.
            </li>
          </ul>
        }
      />
      <Text type="secondary" style={{ display: 'block', marginBottom: 12, fontSize: 12 }}>
        The registry is the "skeleton" layer: pages → elements → steps.
      </Text>

      {/* Compact toolbar — the parent OntologyBrowser owns the project selector */}
      <Space style={{ marginBottom: 12 }} wrap>
        {hasData && <Tag color="blue">{elements.length} elements</Tag>}
        {artifactSource && (
          <Tag color={artifactSource === 'db' ? 'green' : 'default'}>source: {artifactSource}</Tag>
        )}
        {truncated && <Tag color="red">truncated</Tag>}
        <Button size="small" icon={<ReloadOutlined />} onClick={() => load(project)}>
          Refresh
        </Button>
      </Space>

      <Spin spinning={loading}>
        {errorMsg ? (
          <Alert
            type="error"
            showIcon
            message="Failed to load element registry"
            description={errorMsg}
            action={
              <Button size="small" onClick={() => load(project)}>
                Retry
              </Button>
            }
          />
        ) : !hasData ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No element registry for this project yet."
          >
            <Button type="primary" onClick={() => load(project)}>
              Retry
            </Button>
          </Empty>
        ) : (
          <Table
            size="small"
            columns={columns}
            dataSource={rows}
            rowKey={(r) => r.rowKey}
            pagination={false}
            scroll={{ x: 'max-content' }}
            expandable={{
              expandedRowRender: (record) =>
                record.kind === 'element' ? renderDriftTimeline(record) : null,
              rowExpandable: (record) =>
                record.kind === 'element' && (record.label_drift_history?.length || 0) > 0,
            }}
          />
        )}
      </Spin>
    </div>
  );
};

export default ElementsTab;
