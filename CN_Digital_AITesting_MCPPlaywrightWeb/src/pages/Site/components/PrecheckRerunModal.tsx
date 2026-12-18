import React, { useState, useEffect, useMemo } from 'react';
import {
  Modal,
  Spin,
  Typography,
  Card,
  Button,
  message,
  Tag,
  Alert,
  Statistic,
  Row,
  Col,
  Empty,
  Table,
  Switch,
  Tooltip,
} from 'antd';
import {
  ReloadOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  WarningOutlined,
  UnlockOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import {
  rerunPrecheckFailed,
  getPrecheckFailedCount,
  type RerunPrecheckResponse,
  type RerunPrecheckCaseResult,
} from '@/api/projectApi';

const { Paragraph, Text } = Typography;

interface PrecheckRerunModalProps {
  visible: boolean;
  onClose: () => void;
  /** Project ID as string to avoid JS Number precision loss for large IDs. */
  projectId: string | number;
  /** Called after a successful re-run so the parent can refresh the test case list. */
  onSuccess?: () => void;
}

type RunState = 'idle' | 'running' | 'completed' | 'error';

/**
 * P1-Task9/10 (harness-runtime-executability-precheck): closed-loop re-run modal.
 *
 * Spec: harness-runtime-executability-precheck/spec.md, requirement #5.
 *
 * Flow:
 *   1. On open: fetch the failed-case count via getPrecheckFailedCount. When N=0,
 *      show an empty state ("No precheck-failed cases to re-check").
 *   2. User clicks "Start Re-run" → POST /TestCase/RerunPrecheckFailed. Modal
 *      switches to "running" state with a progress spinner (the operation can
 *      take 1-5 minutes depending on case count).
 *   3. On success: show summary stats (Total/Passed/Failed/Skipped/Unblocked) +
 *      an expandable "Still failed" table with precheck_failed_step + reason.
 *      Auto-unblocked cases are flagged with an UnlockOutlined icon.
 *   4. On error: show an Alert with the error message.
 *
 * Auto-unblock policy (spec "Open Questions" point 1, default = auto-unblock):
 * when a precheck-failed case re-runs and PASSES, RunStatus is reset from
 * Blocked to NoStart so the case becomes eligible for the next batch run.
 */
const PrecheckRerunModal: React.FC<PrecheckRerunModalProps> = ({
  visible,
  onClose,
  projectId,
  onSuccess,
}) => {
  const [failedCount, setFailedCount] = useState<number>(0);
  const [countLoading, setCountLoading] = useState(false);
  const [runState, setRunState] = useState<RunState>('idle');
  const [response, setResponse] = useState<RerunPrecheckResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [includeNotRun, setIncludeNotRun] = useState(false);
  const [headed, setHeaded] = useState(false);

  // Reset state every time the modal opens (so stale results don't persist).
  useEffect(() => {
    if (visible) {
      setRunState('idle');
      setResponse(null);
      setErrorMsg(null);
      fetchFailedCount();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, projectId]);

  const fetchFailedCount = async () => {
    if (!projectId) {
      setFailedCount(0);
      return;
    }
    setCountLoading(true);
    try {
      const count = await getPrecheckFailedCount(projectId);
      setFailedCount(count);
    } catch {
      // Silent — the button is still usable, the count is just for display.
      setFailedCount(0);
    } finally {
      setCountLoading(false);
    }
  };

  const handleStartRerun = async () => {
    if (!projectId) {
      message.error('No project selected');
      return;
    }
    setRunState('running');
    setErrorMsg(null);
    setResponse(null);
    try {
      const result = await rerunPrecheckFailed({
        ProjectId: projectId,
        Headed: headed,
        IncludeNotRun: includeNotRun,
      });
      setResponse(result);
      setRunState('completed');
      if (result.ErrorMessage) {
        // Backend returned a partial result with an error note — surface it.
        message.warning(result.ErrorMessage);
      } else {
        message.success(
          `Re-run complete: ${result.Passed} passed, ${result.Failed} still failed, ` +
          `${result.Unblocked} auto-unblocked`
        );
      }
      // Refresh the failed count after a successful run.
      fetchFailedCount();
      // Notify parent so it can refresh the test case list (RunStatus may have changed).
      onSuccess?.();
    } catch (err: any) {
      const msg = err?.message || 'Failed to re-run precheck';
      setErrorMsg(msg);
      setRunState('error');
      message.error(msg);
    }
  };

  // ── Derived data for the "Still failed" table ────────────────────────────
  const stillFailedCases = useMemo<RerunPrecheckCaseResult[]>(() => {
    if (!response?.Results) return [];
    return response.Results.filter((r) => r.PrecheckResult === 'failed');
  }, [response]);

  const unblockedCases = useMemo<RerunPrecheckCaseResult[]>(() => {
    if (!response?.Results) return [];
    return response.Results.filter((r) => r.WasUnblocked);
  }, [response]);

  const failedColumns = [
    {
      title: 'Case',
      dataIndex: 'TestName',
      key: 'TestName',
      width: 320,
      render: (text: string, record: RerunPrecheckCaseResult) => (
        <div>
          <Text strong>{text || `TC-${record.TestCaseId}`}</Text>
          <div style={{ fontSize: 11, color: '#999' }}>ID: {record.TestCaseId}</div>
        </div>
      ),
    },
    {
      title: 'Failed Step',
      dataIndex: 'PrecheckFailedStep',
      key: 'PrecheckFailedStep',
      width: 100,
      render: (step: number | null) =>
        step ? <Tag color="red">Step {step}</Tag> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Reason',
      dataIndex: 'PrecheckFailedReason',
      key: 'PrecheckFailedReason',
      render: (reason: string | null) =>
        reason ? (
          <Paragraph
            style={{ margin: 0, fontSize: 12, whiteSpace: 'pre-wrap' }}
            type="secondary"
          >
            {reason}
          </Paragraph>
        ) : (
          <Text type="secondary">—</Text>
        ),
    },
  ];

  // ── Render helpers ────────────────────────────────────────────────────────

  const renderSummaryStats = () => {
    if (!response) return null;
    return (
      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        <Col span={4}>
          <Card size="small">
            <Statistic
              title="Total"
              value={response.Total}
              prefix={<ThunderboltOutlined style={{ color: '#1890ff' }} />}
            />
          </Card>
        </Col>
        <Col span={5}>
          <Card size="small">
            <Statistic
              title="Passed"
              value={response.Passed}
              valueStyle={{ color: '#52c41a' }}
              prefix={<CheckCircleOutlined />}
            />
          </Card>
        </Col>
        <Col span={5}>
          <Card size="small">
            <Statistic
              title="Still Failed"
              value={response.Failed}
              valueStyle={{ color: '#ff4d4f' }}
              prefix={<CloseCircleOutlined />}
            />
          </Card>
        </Col>
        <Col span={5}>
          <Card size="small">
            <Statistic
              title="Skipped"
              value={response.Skipped}
              valueStyle={{ color: '#faad14' }}
              prefix={<WarningOutlined />}
            />
          </Card>
        </Col>
        <Col span={5}>
          <Card size="small">
            <Statistic
              title="Auto-Unblocked"
              value={response.Unblocked}
              valueStyle={{ color: '#722ed1' }}
              prefix={<UnlockOutlined />}
            />
          </Card>
        </Col>
      </Row>
    );
  };

  const renderIdle = () => (
    <div style={{ padding: '8px 0' }}>
      {countLoading ? (
        <div style={{ textAlign: 'center', padding: '24px 0' }}>
          <Spin size="small" />
          <Paragraph type="secondary" style={{ marginTop: 12 }}>
            Checking precheck-failed cases...
          </Paragraph>
        </div>
      ) : failedCount === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            <span>
              No precheck-failed cases for this project.
              <br />
              <Text type="secondary" style={{ fontSize: 12 }}>
                Toggle "Include not-run" below to also re-check legacy cases that
                have never been prechecked.
              </Text>
            </span>
          }
        />
      ) : (
        <Alert
          type="info"
          showIcon
          message={`${failedCount} precheck-failed case(s) will be re-checked`}
          description={
            <div>
              <Paragraph style={{ margin: '4px 0 8px', fontSize: 13 }}>
                The runtime executability precheck will re-run the first 4 steps of
                each case against a fresh headless browser session. Cases that now
                pass will be auto-unblocked (RunStatus: Blocked → NoStart) so they
                become eligible for the next batch run.
              </Paragraph>
              <Paragraph type="secondary" style={{ margin: 0, fontSize: 12 }}>
                This operation can take 1-5 minutes depending on case count.
              </Paragraph>
            </div>
          }
        />
      )}

      <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
        <Tooltip title="When ON, also re-check cases with PrecheckResult = not_run (legacy cases that have never been prechecked). Default OFF — only re-check failed cases.">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Switch size="small" checked={includeNotRun} onChange={setIncludeNotRun} />
            <Text style={{ fontSize: 13 }}>Include not-run cases</Text>
          </div>
        </Tooltip>
        <Tooltip title="When ON, run the precheck browser in headed mode for debugging. Default OFF (headless — faster, CI-friendly).">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Switch size="small" checked={headed} onChange={setHeaded} />
            <Text style={{ fontSize: 13 }}>Headed mode (debug)</Text>
          </div>
        </Tooltip>
      </div>

      <div style={{ marginTop: 24, textAlign: 'right' }}>
        <Button onClick={onClose} style={{ marginRight: 8 }}>
          Cancel
        </Button>
        <Button
          type="primary"
          danger
          icon={<ReloadOutlined />}
          onClick={handleStartRerun}
          disabled={failedCount === 0 && !includeNotRun}
        >
          Start Re-run
        </Button>
      </div>
    </div>
  );

  const renderRunning = () => (
    <div style={{ textAlign: 'center', padding: '48px 0' }}>
      <Spin size="large" />
      <Paragraph style={{ marginTop: 16, fontSize: 14 }}>
        Re-running precheck against {failedCount || 'failed'} case(s)...
      </Paragraph>
      <Paragraph type="secondary" style={{ fontSize: 12 }}>
        This operation can take 1-5 minutes. The precheck launches a headless
        browser session and executes the first 4 steps of each case.
      </Paragraph>
    </div>
  );

  const renderCompleted = () => {
    if (!response) return null;
    return (
      <div>
        {response.ErrorMessage && (
          <Alert
            type="warning"
            showIcon
            message="Partial result with errors"
            description={response.ErrorMessage}
            style={{ marginBottom: 12 }}
          />
        )}

        {response.Unblocked > 0 && (
          <Alert
            type="success"
            showIcon
            icon={<UnlockOutlined />}
            message={`${response.Unblocked} case(s) auto-unblocked`}
            description={
              <span>
                These cases flipped from <Tag color="red">failed</Tag> →{' '}
                <Tag color="green">passed</Tag> and had their RunStatus reset from{' '}
                <Tag>Blocked</Tag> → <Tag color="blue">NoStart</Tag>. They are now
                eligible for the next batch run.
              </span>
            }
            style={{ marginBottom: 12 }}
          />
        )}

        {renderSummaryStats()}

        {unblockedCases.length > 0 && (
          <Card
            size="small"
            title={
              <span>
                <UnlockOutlined style={{ marginRight: 6, color: '#722ed1' }} />
                Auto-Unblocked Cases ({unblockedCases.length})
              </span>
            }
            style={{ marginBottom: 12 }}
          >
            <ul style={{ margin: 0, paddingLeft: 20 }}>
              {unblockedCases.map((c) => (
                <li key={c.TestCaseId}>
                  <Text strong>{c.TestName || `TC-${c.TestCaseId}`}</Text>{' '}
                  <Tag color="orange">{c.PreviousResult}</Tag> →{' '}
                  <Tag color="green">{c.PrecheckResult}</Tag>
                </li>
              ))}
            </ul>
          </Card>
        )}

        <Card
          size="small"
          title={
            <span>
              <CloseCircleOutlined style={{ marginRight: 6, color: '#ff4d4f' }} />
              Still Failed Cases ({stillFailedCases.length})
            </span>
          }
        >
          {stillFailedCases.length === 0 ? (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="No still-failed cases — all passed!"
            />
          ) : (
            <Table<RerunPrecheckCaseResult>
              dataSource={stillFailedCases}
              columns={failedColumns}
              rowKey={(r) => r.TestCaseId}
              pagination={{ pageSize: 10, size: 'small' }}
              size="small"
              scroll={{ x: 'max-content' }}
            />
          )}
        </Card>

        <div style={{ marginTop: 16, textAlign: 'right' }}>
          <Button onClick={onClose}>Close</Button>
        </div>
      </div>
    );
  };

  const renderError = () => (
    <div>
      <Alert
        type="error"
        showIcon
        message="Re-run precheck failed"
        description={errorMsg || 'Unknown error'}
        style={{ marginBottom: 12 }}
      />
      <div style={{ textAlign: 'right' }}>
        <Button onClick={onClose} style={{ marginRight: 8 }}>
          Close
        </Button>
        <Button type="primary" onClick={() => setRunState('idle')}>
          Back to Start
        </Button>
      </div>
    </div>
  );

  return (
    <Modal
      title={
        <span>
          <ReloadOutlined style={{ marginRight: 8 }} />
          Re-run Precheck (Runtime Executability)
        </span>
      }
      open={visible}
      onCancel={onClose}
      footer={null}
      width={960}
      styles={{ body: { padding: 24, maxHeight: '80vh', overflowY: 'auto' } }}
      destroyOnHidden
    >
      {runState === 'idle' && renderIdle()}
      {runState === 'running' && renderRunning()}
      {runState === 'completed' && renderCompleted()}
      {runState === 'error' && renderError()}
    </Modal>
  );
};

export default PrecheckRerunModal;
