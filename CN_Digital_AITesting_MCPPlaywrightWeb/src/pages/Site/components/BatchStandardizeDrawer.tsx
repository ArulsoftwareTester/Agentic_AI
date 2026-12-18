/**
 * BatchStandardizeDrawer — status Drawer for the suite "Batch Standardize"
 * job (P-Fix-BatchStandardize-StatusUI, 2026-09-10).
 *
 * Opens from the toolbar badge next to the Batch Standardize button. Shows:
 *   1. Job summary — status tag, start/finish time, current stage, error.
 *   2. Per-case persistence results — derived from the job's own log lines
 *      (parseStandardizePerCaseResults); names resolved from the suite case
 *      list. Case ids the run never persisted (gate-skipped / LLM-empty) are
 *      summarised as a "not updated" count — the backend persists ALL cases
 *      in one burst at the end of the run, so no per-case lines exist for
 *      that group.
 *   3. Live log tail (same dark style as DriftRecoveryCard).
 *
 * Polling lives in useBatchStandardizeJob; this component is presentation
 * over the job snapshot props.
 */
import React, { useEffect, useMemo, useRef } from 'react';
import { Alert, Badge, Drawer, List, Space, Spin, Tag, Tooltip, Typography } from 'antd';
import {
    CheckCircleOutlined,
    CloseCircleOutlined,
} from '@ant-design/icons';
import type { TestCase } from '../types';
import {
    parseStandardizePerCaseResults,
    type StandardizePerCaseVerdict,
} from '../hooks/useBatchStandardizeJob';

const { Text } = Typography;

const StatusTag = ({ status }: { status: string }) => {
    if (status === 'running') return <Badge status="processing" text="Running" />;
    if (status === 'success') return <Tag color="success">Success</Tag>;
    if (status === 'partial_success') return <Tag color="warning">Partial</Tag>;
    if (status === '') return <Tag>No job yet</Tag>;
    return <Tag color="error">{status}</Tag>;
};

const fmtTime = (iso: string) =>
    iso ? new Date(iso).toLocaleTimeString('en-GB', { hour12: false }) : '—';

interface BatchStandardizeDrawerProps {
    open: boolean;
    onClose: () => void;
    status: string;
    stage: string;
    startedAt: string;
    finishedAt: string;
    error: string;
    logs: string[];
    caseCount: number;
    /** Suite case list (current page) — resolves case ids to names. */
    cases: TestCase[];
}

interface PerCaseRow {
    id: string;
    name: string;
    verdict: StandardizePerCaseVerdict;
}

const BatchStandardizeDrawer: React.FC<BatchStandardizeDrawerProps> = ({
    open,
    onClose,
    status,
    stage,
    startedAt,
    finishedAt,
    error,
    logs,
    caseCount,
    cases,
}) => {
    const running = status === 'running';
    const terminal = status !== '' && status !== 'running';

    const perCase = useMemo(
        () => parseStandardizePerCaseResults(logs),
        [logs],
    );

    const nameById = useMemo(() => {
        const m = new Map<string, string>();
        (cases || []).forEach((c) => {
            if (c?.Id != null) m.set(String(c.Id), c.TestName || `Case ${c.Id}`);
        });
        return m;
    }, [cases]);

    // Failures first, then successes — the eye lands on what needs attention.
    const rows = useMemo<PerCaseRow[]>(() => {
        const failed: PerCaseRow[] = [];
        const ok: PerCaseRow[] = [];
        perCase.forEach((verdict, id) => {
            const row = { id, name: nameById.get(id) || `Case ${id}`, verdict };
            (verdict === 'ok' ? ok : failed).push(row);
        });
        return [...failed, ...ok];
    }, [perCase, nameById]);
    const failedCount = rows.filter((r) => r.verdict === 'failed').length;
    const okCount = perCase.size - failedCount;

    // Cases the run never persisted (gate-skipped / LLM-empty). Only knowable
    // at a terminal state — while running, absence just means "not yet".
    const notUpdated = terminal
        ? Math.max(0, (caseCount || perCase.size) - perCase.size)
        : 0;

    const logBoxRef = useRef<HTMLDivElement>(null);
    useEffect(() => {
        if (open && logBoxRef.current) {
            logBoxRef.current.scrollTop = logBoxRef.current.scrollHeight;
        }
    }, [logs, open]);

    return (
        <Drawer
            title="Batch Standardize Status"
            width={480}
            open={open}
            onClose={onClose}
        >
            {/* 1. Job summary */}
            <Space direction="vertical" size={6} style={{ width: '100%' }}>
                <Space size={8} wrap>
                    <StatusTag status={status} />
                    <Text type="secondary" style={{ fontSize: 12 }}>
                        Start {fmtTime(startedAt)} · Finish {fmtTime(finishedAt)}
                    </Text>
                </Space>
                {running && (
                    <Text style={{ fontSize: 12 }}>
                        <Spin size="small" style={{ marginRight: 6 }} />
                        {stage || 'starting...'}
                    </Text>
                )}
                {terminal && (
                    <Space size={4} wrap>
                        <Tag color="success" style={{ marginInlineEnd: 0 }}>
                            OK {okCount}
                        </Tag>
                        <Tag color="error" style={{ marginInlineEnd: 0 }}>
                            Failed {failedCount}
                        </Tag>
                        {notUpdated > 0 && (
                            <Tag color="warning" style={{ marginInlineEnd: 0 }}>
                                Not updated {notUpdated}
                            </Tag>
                        )}
                    </Space>
                )}
                {error && <Alert type="error" showIcon message={error} />}
                {running && (
                    <Alert
                        type="info"
                        showIcon
                        message={`LLM standardizing ${caseCount || '…'} case(s) — per-case results appear as hints are persisted at the end of the run.`}
                    />
                )}
            </Space>

            {/* 2. Per-case persistence results (failures first) */}
            {terminal && (
                <List
                    size="small"
                    style={{ marginTop: 12 }}
                    dataSource={rows}
                    renderItem={(row) => (
                        <List.Item style={{ padding: '4px 0' }}>
                            <Space size={8}>
                                {row.verdict === 'ok' ? (
                                    <CheckCircleOutlined style={{ color: '#52c41a' }} />
                                ) : (
                                    <CloseCircleOutlined style={{ color: '#ff4d4f' }} />
                                )}
                                <Tooltip title={`caseId=${row.id}`} placement="left">
                                    <Text style={{ fontSize: 12 }}>
                                        {row.name}
                                    </Text>
                                </Tooltip>
                                {row.verdict === 'failed' && (
                                    <Text type="danger" style={{ fontSize: 12 }}>
                                        persist failed
                                    </Text>
                                )}
                            </Space>
                        </List.Item>
                    )}
                    locale={{ emptyText: 'No per-case persistence lines in job logs' }}
                />
            )}
            {terminal && notUpdated > 0 && (
                <Alert
                    type="warning"
                    showIcon
                    style={{ marginTop: 8 }}
                    message={`${notUpdated} case(s) not updated by this run (hint gate skipped or LLM produced nothing) — existing hints preserved.`}
                />
            )}

            {/* 3. Live log tail */}
            <div
                ref={logBoxRef}
                style={{
                    marginTop: 12,
                    padding: '6px 10px',
                    maxHeight: 260,
                    overflowY: 'auto',
                    backgroundColor: '#1f1f2e',
                    borderRadius: 4,
                    fontSize: 12,
                    lineHeight: '18px',
                    color: 'rgba(255,255,255,0.85)',
                    whiteSpace: 'pre-wrap',
                    wordBreak: 'break-all',
                }}
            >
                {logs.length > 0
                    ? logs.slice(-200).map((line, idx) => (
                        <div key={idx}>{line}</div>
                    ))
                    : 'Waiting for logs...'}
            </div>
        </Drawer>
    );
};

export default BatchStandardizeDrawer;
