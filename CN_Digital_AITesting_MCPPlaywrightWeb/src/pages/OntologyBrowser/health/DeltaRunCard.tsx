/**
 * Ontology Health — Delta Run card (spec: reflect-ontology-ai-first-dimensions
 * Task 5.2). Minimal launch point for the thin orchestrator
 * scripts/ops/delta_run.py (Task 4) via the trigger channel POST
 * /api/harness/delta-run (Task 5.1, MCP server port 8002).
 *
 * EXACT minimal flow — no scope dropdown, no (page,label) reverse lookup:
 *   two buttons → dry-run estimate (affected case count / report as-of /
 *   planned commands) → explicit user confirm → execute. Default dry-run,
 *   NEVER auto-executes.
 */
import React, { useState } from 'react';
import { Alert, Button, Card, Popconfirm, Space, Tag, Typography } from 'antd';
import { RocketOutlined } from '@ant-design/icons';
import { getDeltaRunStatus, triggerDeltaRun } from '@/api/projectApi';
import type { DeltaRunReport } from '@/api/projectApi';

const { Text } = Typography;

type DeltaRunMode = 'rerun-affected' | 'regen-delta';

/** Extract the server-provided message from an axios error (silent:true →
 * the interceptor does not toast; the card renders its own Alert). */
const extractError = (err: unknown): string => {
  const e = err as { response?: { data?: { error?: string; output_tail?: string } }; message?: string };
  return (
    e?.response?.data?.error ||
    e?.response?.data?.output_tail?.slice(-500) ||
    e?.message ||
    String(err)
  );
};

const MODE_LABEL: Record<DeltaRunMode, string> = {
  'rerun-affected': 'Rerun affected',
  'regen-delta': 'Regenerate delta',
};

const DeltaRunCard: React.FC<{ project: string }> = ({ project }) => {
  const [busyMode, setBusyMode] = useState<DeltaRunMode | null>(null);
  const [estimate, setEstimate] = useState<DeltaRunReport | null>(null);
  const [executing, setExecuting] = useState(false);
  const [launchedMode, setLaunchedMode] = useState<DeltaRunMode | null>(null);
  const [statusLine, setStatusLine] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  const busy = busyMode !== null || executing;

  /** Step 1: always a DRY-RUN first — shows the estimate, never executes. */
  const runDryRun = async (mode: DeltaRunMode) => {
    setBusyMode(mode);
    setErrorMsg('');
    setEstimate(null);
    setLaunchedMode(null);
    setStatusLine('');
    try {
      const res: any = await triggerDeltaRun(project, mode, false);
      setEstimate((res?.data ?? res) as DeltaRunReport);
    } catch (err) {
      setErrorMsg(extractError(err));
    } finally {
      setBusyMode(null);
    }
  };

  /** Step 2: only on explicit user click (Popconfirm confirm) — execute:true. */
  const executeDeltaRun = async () => {
    if (!estimate) return;
    const mode = estimate.mode as DeltaRunMode;
    setExecuting(true);
    setErrorMsg('');
    setStatusLine('');
    try {
      const res: any = await triggerDeltaRun(project, mode, true);
      const payload = (res?.data ?? res) as DeltaRunReport;
      if (payload?.started) {
        setLaunchedMode(mode);
        setEstimate(null);
      } else {
        setErrorMsg(payload ? 'unexpected execute response' : 'empty response');
      }
    } catch (err) {
      setErrorMsg(extractError(err));
    } finally {
      setExecuting(false);
    }
  };

  /** One-shot background status check (no polling loop — minimal flow). */
  const checkStatus = async () => {
    setStatusLine('checking…');
    try {
      const res: any = await getDeltaRunStatus(project);
      const payload = (res?.data ?? res) as DeltaRunReport;
      if (payload?.running) {
        setStatusLine('running in background…');
      } else {
        setStatusLine(
          `last run: mode=${payload?.mode ?? '—'} exit=${payload?.exit_code ?? '—'} finished_at=${payload?.finished_at || '—'}`,
        );
      }
    } catch {
      setStatusLine('no delta-run report yet');
    }
  };

  const stepsDisabled = !project;

  return (
    <Card
      id="ontology-health-delta-run"
      size="small"
      style={{ marginBottom: 16 }}
      title={
        <Space>
          <RocketOutlined />
          <span>Delta Run</span>
        </Space>
      }
    >
      <Text type="secondary" style={{ display: 'block', marginBottom: 8, fontSize: 12 }}>
        Ontology evolution → rerun only the affected cases instead of the full pipeline; default
        dry-run, execution requires explicit confirmation.
      </Text>

      <Space wrap style={{ marginBottom: 4 }}>
        <Button
          size="small"
          type="primary"
          loading={busyMode === 'rerun-affected'}
          disabled={busy}
          onClick={() => runDryRun('rerun-affected')}
        >
          Rerun affected
        </Button>
        <Button
          size="small"
          type="primary"
          loading={busyMode === 'regen-delta'}
          disabled={busy}
          onClick={() => runDryRun('regen-delta')}
        >
          Regenerate delta
        </Button>
        <Button size="small" onClick={checkStatus} disabled={busy || stepsDisabled}>
          Check status
        </Button>
        {stepsDisabled && <Tag color="orange">select a project first</Tag>}
      </Space>

      {statusLine && (
        <div style={{ marginTop: 8 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {statusLine}
          </Text>
        </div>
      )}

      {errorMsg && (
        <Alert
          type="error"
          showIcon
          closable
          style={{ marginTop: 8 }}
          message="Delta Run failed"
          description={<span style={{ whiteSpace: 'pre-wrap' }}>{errorMsg}</span>}
        />
      )}

      {estimate && (
        <div
          style={{
            marginTop: 8,
            padding: '8px 12px',
            border: '1px solid #d9d9d9',
            borderRadius: 4,
          }}
        >
          <Space wrap size={4} style={{ marginBottom: 4 }}>
            <Tag color="blue">Dry-run estimate</Tag>
            <Tag>{MODE_LABEL[estimate.mode as DeltaRunMode] ?? estimate.mode}</Tag>
            <Text strong>affected cases: {estimate.affected_cases ?? '—'}</Text>
          </Space>
          <div style={{ fontSize: 12 }}>
            <Text type="secondary">
              source report as-of: {estimate.as_of ?? '—'}
            </Text>
          </div>
          {estimate.planned_steps && estimate.planned_steps.length > 0 && (
            <div style={{ marginTop: 4, fontSize: 12 }}>
              <Text type="secondary" style={{ display: 'block' }}>
                planned steps:
              </Text>
              {estimate.planned_steps.map((s, i) => (
                <div key={`${s.label}-${i}`} style={{ paddingLeft: 8 }}>
                  <Text type="secondary">{i + 1}. {s.label}</Text>
                  <br />
                  <Text code style={{ fontSize: 11, wordBreak: 'break-all' }}>
                    {s.command}
                  </Text>
                </div>
              ))}
            </div>
          )}
          <Space wrap style={{ marginTop: 8 }}>
            <Popconfirm
              title="Execute delta run?"
              description="This runs for a long time (canary + pool)."
              okText="Execute"
              cancelText="Cancel"
              onConfirm={executeDeltaRun}
            >
              <Button size="small" type="primary" danger loading={executing}>
                Execute
              </Button>
            </Popconfirm>
            <Button size="small" disabled={executing} onClick={() => setEstimate(null)}>
              Cancel
            </Button>
          </Space>
        </div>
      )}

      {launchedMode && (
        <Alert
          type="success"
          showIcon
          closable
          style={{ marginTop: 8 }}
          message={`Delta run started — ${MODE_LABEL[launchedMode]}`}
          description={
            <span style={{ fontSize: 12 }}>
              Live results follow the canary pool in the .NET suite UI; the Health tab metrics area
              (as-of stamps) refreshes after the next report iteration — use the Refresh button
              above.
            </span>
          }
        />
      )}
    </Card>
  );
};

export default DeltaRunCard;
