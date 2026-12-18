import { useEffect, useState, type CSSProperties } from 'react';
import { Card, Table, Tag, Tooltip, Typography, Button, Space, Alert, Empty } from 'antd';
import { ReloadOutlined, HistoryOutlined, StopOutlined, ExclamationCircleOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { listRecentHarnessRuns, cancelHarnessPipeline } from '@/api/projectApi';
import type { HarnessStatusResult } from '@/api/projectApi';

const { Text } = Typography;

/** Props for the RunHistoryCard. */
export interface RunHistoryCardProps {
  /** Numeric project ID (from URL ?project=123). When provided, only runs for
   * this project are shown (server-side filter). When null/empty, all recent
   * runs are shown. */
  projectId: string | null;
  /** Project name slug (e.g., "testing_coworker") — for display. */
  projectName: string;
  /** Current live run ID (so the table can highlight the active row). */
  currentRunId: string | null;
  /** Called when the user clicks "Stop" on a running row. */
  onStop?: (runId: string) => void;
}

const cardStyle: CSSProperties = {
  marginBottom: 16,
  borderRadius: 10,
  border: '1px solid #e6f4ff',
  boxShadow: '0 2px 8px rgba(24, 144, 255, 0.08)',
};

const headerStyle: CSSProperties = {
  background: 'linear-gradient(90deg, #e6f4ff 0%, #fff 100%)',
  borderBottom: '1px solid #e6f4ff',
  padding: '12px 16px',
  borderRadius: '10px 10px 0 0',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
};

interface RunHistoryRow extends HarnessStatusResult {
  key: string;
  /** Whether this run was started on another machine (in-memory miss +
   * DB has the row). Shows "abandoned" status for stale "running" rows. */
  isCrossMachine?: boolean;
}

const STATUS_TAG_COLOR: Record<string, string> = {
  running: 'processing',
  success: 'success',
  failed: 'error',
  cancelled: 'warning',
  not_found: 'default',
  abandoned: 'warning',
};

function formatTimestamp(iso?: string): string {
  if (!iso || iso.startsWith('0001-01-01')) return '—';
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '—';
    return d.toLocaleString();
  } catch {
    return iso;
  }
}

function formatDuration(start?: string, end?: string): string {
  if (!start) return '—';
  const startMs = new Date(start).getTime();
  const endMs = end ? new Date(end).getTime() : Date.now();
  const durSec = Math.max(0, Math.round((endMs - startMs) / 1000));
  if (durSec < 60) return `${durSec}s`;
  const min = Math.floor(durSec / 60);
  const sec = durSec % 60;
  return `${min}m ${sec}s`;
}

/** RunHistoryCard — spec harness-business-content-persist-to-db Task 10.
 *
 * Lists recent harness pipeline runs from the backend DB (HarnessRunEntity),
 * visible across machines. Each row shows run ID, status, started/finished
 * timestamps, duration, and mode. Running rows on the current machine show
 * a "Stop" button; running rows from another machine show "cannot_cancel"
 * tooltip (subprocess handle is process-local). */
const RunHistoryCard: React.FC<RunHistoryCardProps> = ({
  projectId: _projectId,
  projectName,
  currentRunId,
  onStop,
}) => {
  const [runs, setRuns] = useState<RunHistoryRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stopError, setStopError] = useState<string | null>(null);

  const fetchRuns = async () => {
    setLoading(true);
    setError(null);
    try {
      // Limit to 3 most recent runs — the card's purpose is to show the
      // user's latest pipeline activity (e.g., "did my last run pass?"),
      // not to be a full audit log. Older runs can be queried via DB.
      const resp = await listRecentHarnessRuns(3);
      const data = (resp.data || []) as HarnessStatusResult[];
      const rows: RunHistoryRow[] = data.map((r) => {
        // If status="running" but the run is NOT the current live runId,
        // it's a stale row from a process restart on this machine OR a
        // row started on another machine. Mark as "abandoned" for display.
        const isStaleRunning =
          r.Status === 'running' && currentRunId && r.RunId !== currentRunId;
        return {
          ...r,
          key: r.RunId,
          Status: isStaleRunning ? 'abandoned' : r.Status,
          isCrossMachine: Boolean(isStaleRunning),
        };
      });
      setRuns(rows);
    } catch (e: any) {
      setError(e?.message || 'Failed to load run history');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRuns();
    // Poll every 10s while mounted — shows new runs + status transitions.
    const interval = setInterval(fetchRuns, 10000);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentRunId]);

  const handleStop = async (runId: string) => {
    setStopError(null);
    try {
      const resp = await cancelHarnessPipeline(runId);
      const ok = resp.data?.cancelled === true;
      if (!ok) {
        // Per spec §Cancel Limitation Acknowledgment: cross-machine cancel
        // returns false. Show explicit message.
        setStopError(
          `This pipeline was started on another machine (or the backend has ` +
            `restarted). Cancel is not supported across machines. The run ` +
            `will be marked as "abandoned" after the next backend restart.`
        );
      } else if (onStop) {
        onStop(runId);
      }
      // Refresh the list to show the updated status.
      fetchRuns();
    } catch (e: any) {
      setStopError(e?.message || 'Failed to cancel pipeline');
    }
  };

  const columns: ColumnsType<RunHistoryRow> = [
    {
      title: 'Run ID',
      dataIndex: 'RunId',
      key: 'RunId',
      width: 180,
      ellipsis: true,
      render: (id: string, row) => (
        <Space size={4}>
          <Tooltip title={id}>
            <Text style={{ fontFamily: 'monospace', fontSize: 12 }}>
              {id?.slice(0, 8)}…
            </Text>
          </Tooltip>
          {row.RunId === currentRunId && (
            <Tag color="blue" style={{ marginLeft: 4, fontSize: 11 }}>
              LIVE
            </Tag>
          )}
        </Space>
      ),
    },
    {
      title: 'Status',
      dataIndex: 'Status',
      key: 'Status',
      width: 110,
      render: (status: string, row) => (
        <Tooltip
          title={
            row.isCrossMachine
              ? 'Stale "running" — started on another machine or before backend restart. Marked abandoned.'
              : status
          }
        >
          <Tag color={STATUS_TAG_COLOR[status] || 'default'}>{status}</Tag>
        </Tooltip>
      ),
    },
    {
      title: 'Mode',
      dataIndex: 'Mode',
      key: 'Mode',
      width: 100,
      render: (m?: string) => (m ? <Tag>{m}</Tag> : '—'),
    },
    {
      title: (
        <Tooltip title="UTC timestamp when the pipeline subprocess was launched.">
          Started
        </Tooltip>
      ),
      dataIndex: 'StartedAt',
      key: 'StartedAt',
      width: 160,
      render: (iso?: string) => <Text type="secondary">{formatTimestamp(iso)}</Text>,
    },
    {
      title: (
        <Tooltip title="UTC timestamp when the pipeline subprocess finished. Blank for running or abandoned runs.">
          Finished
        </Tooltip>
      ),
      dataIndex: 'FinishedAt',
      key: 'FinishedAt',
      width: 160,
      render: (iso?: string, row?: RunHistoryRow) => {
        if ((!iso || iso.startsWith('0001-01-01')) && row?.Status === 'running') {
          return <Tag color="processing">running…</Tag>;
        }
        return <Text type="secondary">{formatTimestamp(iso)}</Text>;
      },
    },
    {
      title: (
        <Tooltip title="Elapsed time from Started to Finished. Updates live for running rows.">
          Duration
        </Tooltip>
      ),
      key: 'duration',
      width: 90,
      render: (_: any, row) => formatDuration(row.StartedAt, row.FinishedAt),
    },
    {
      title: 'Exit',
      dataIndex: 'ExitCode',
      key: 'ExitCode',
      width: 60,
      render: (code?: number) =>
        code === undefined || code === null ? (
          '—'
        ) : code === 0 ? (
          <Tag color="success">0</Tag>
        ) : (
          <Tag color="error">{code}</Tag>
        ),
    },
    {
      title: (
        <Tooltip title="Stop button only appears for runs started on this machine. Cross-machine runs cannot be cancelled (subprocess handle is process-local).">
          Action
        </Tooltip>
      ),
      key: 'action',
      width: 90,
      render: (_: any, row) =>
        row.Status === 'running' ? (
          <Button
            size="small"
            danger
            icon={<StopOutlined />}
            onClick={() => handleStop(row.RunId)}
          >
            Stop
          </Button>
        ) : (
          <Text type="secondary" style={{ fontSize: 12 }}>
            —
          </Text>
        ),
    },
  ];

  return (
    <Card
      size="small"
      style={cardStyle}
      styles={{ header: headerStyle, body: { padding: 0 } }}
      title={
        <Space>
          <HistoryOutlined style={{ color: '#1677ff' }} />
          <span>Pipeline Run History</span>
          <Text type="secondary" style={{ fontSize: 12, fontWeight: 'normal' }}>
            (cross-machine — sourced from DB)
          </Text>
        </Space>
      }
      extra={
        <Button
          icon={<ReloadOutlined />}
          size="small"
          onClick={fetchRuns}
          loading={loading}
        >
          Refresh
        </Button>
      }
    >
      {stopError && (
        <Alert
          type="warning"
          showIcon
          icon={<ExclamationCircleOutlined />}
          message={stopError}
          closable
          onClose={() => setStopError(null)}
          style={{ margin: 8 }}
        />
      )}
      {error ? (
        <Alert
          type="error"
          message="Failed to load run history"
          description={error}
          showIcon
          style={{ margin: 8 }}
        />
      ) : runs.length === 0 && !loading ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={`No harness runs yet for project "${projectName}"`}
          style={{ padding: 24 }}
        />
      ) : (
        <Table<RunHistoryRow>
          columns={columns}
          dataSource={runs}
          loading={loading}
          pagination={false}
          size="small"
          scroll={{ x: 900 }}
        />
      )}
    </Card>
  );
};

export default RunHistoryCard;
