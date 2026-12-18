/**
 * DriftRecoveryCard — the project-level "UI Drift Recovery" one-click card.
 *
 * Self-contained: embeds the useDriftRecovery hook, so any suite page
 * (Site.tsx at /suite, TestSuite.tsx at /testSuite) renders it with just
 * `<DriftRecoveryCard />`. Badge = GetUiDriftStatusCount; button = POST
 * /api/Harness/RunDriftRecovery; progress via the same /api/Harness/Status
 * 2s poll as suite harness runs.
 */
import { Button, Card, Flex, Space, Spin, Tag, Tooltip } from 'antd';
import { ThunderboltOutlined, AuditOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useEffect } from 'react';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';
import { useDriftRecovery, type UseDriftRecoveryOptions } from '@/hooks/useDriftRecovery';

/** Counts + job status fed up to the host page's collapsed badge button. */
export interface DriftRecoveryCounts {
    driftedCount: number | null;
    smokePendingCount: number | null;
    status: string;
}

interface DriftRecoveryCardProps extends UseDriftRecoveryOptions {
    /** Extra styles for the wrapper Card (defaults match the suite pages). */
    style?: React.CSSProperties;
    /** Current drift-verdict baseline version (e.g. "v1.2") — sourced by the
     *  host page from the version summary or the mode of its suite members'
     *  DriftBaselineVersion (spec: versioned-baseline-drift-triage). */
    driftBaselineVersion?: string | null;
    /** Host badge feed — reports counts + job status so the host page can
     *  render the collapsed "Drift Recovery" button badge while this card
     *  lives inside a Drawer (P-Fix-BatchStandardize-StatusUI). */
    onCountsChange?: (counts: DriftRecoveryCounts) => void;
}

const DriftRecoveryCard = ({ style, driftBaselineVersion, onCountsChange, ...hookOptions }: DriftRecoveryCardProps) => {
    const navigate = useNavigate();
    const {
        driftedCount,
        smokePendingCount,
        driftRecoveryStatus,
        driftRecoveryStage,
        driftRecoveryLogs,
        driftRecoverySummary,
        handleDriftRecoveryClick,
    } = useDriftRecovery(hookOptions);

    useEffect(() => {
        onCountsChange?.({ driftedCount, smokePendingCount, status: driftRecoveryStatus });
    }, [driftedCount, smokePendingCount, driftRecoveryStatus, onCountsChange]);

    return (
        <Card
            bordered
            size="small"
            style={{
                marginBottom: 12,
                borderColor: '#323248',
                ...style,
            }}
            styles={{
                header: {
                    backgroundColor: '#323248',
                    color: '#fff',
                    borderBottom: 'none',
                    padding: '8px 16px',
                    minHeight: 36,
                },
                body: { padding: '12px 16px' },
            }}
            title={
                <span style={{ color: '#fff', fontWeight: 600 }}>
                    UI Drift Recovery
                    <Tag
                        color={driftedCount != null && driftedCount > 0 ? '#faad14' : '#52c41a'}
                        style={{ marginLeft: 8, borderRadius: 10 }}
                    >
                        {driftedCount == null ? '-' : driftedCount}
                    </Tag>
                    {/* Current drift-verdict baseline version (spec:
                        versioned-baseline-drift-triage) — shown only when the
                        host page resolved one. */}
                    {driftBaselineVersion ? (
                        <Tooltip title="Drift verdict baseline version" placement="top">
                            <Tag color="blue" style={{ marginLeft: 4, borderRadius: 10 }}>
                                @ {driftBaselineVersion}
                            </Tag>
                        </Tooltip>
                    ) : null}
                </span>
            }
        >
            <Flex align="middle" gap="12px" wrap="wrap">
                {driftedCount != null && driftedCount > 0 ? (
                    <Button
                        type="primary"
                        className={PRIMARY_CTA_GRADIENT_CLASS}
                        style={primaryCtaButtonStyle}
                        icon={<ThunderboltOutlined />}
                        onClick={handleDriftRecoveryClick}
                        disabled={driftRecoveryStatus === 'running'}
                    >
                        One-Click Recovery
                    </Button>
                ) : (
                    <Tooltip title="No UI drift pending recovery" placement="top">
                        <Button icon={<ThunderboltOutlined />} disabled>
                            One-Click Recovery
                        </Button>
                    </Tooltip>
                )}
                <span style={{ fontSize: 12, color: 'inherit' }}>
                    {driftedCount != null && driftedCount > 0
                        ? `${driftedCount} cases pending UI drift recovery`
                        : 'No UI drift pending recovery'}
                </span>
                {driftRecoveryStatus === 'running' && (
                    <span style={{ fontSize: 12, color: '#0958d9' }}>
                        <Spin size="small" style={{ marginRight: 4 }} />
                        UI Drift Recovery: {driftRecoveryStage || 'starting...'}
                    </span>
                )}
            </Flex>
            {/* Smoke-review block — persistent surface for Added-element
                smoke cases (Tag='ui-drift'). Count loads on mount and after
                each recovery; the button deep-links to the Library page with
                the tag filter pre-applied. */}
            <Flex align="middle" gap="12px" wrap="wrap" style={{ marginTop: 8 }}>
                <Tag
                    color={smokePendingCount != null && smokePendingCount > 0 ? '#722ed1' : 'default'}
                    style={{ borderRadius: 10, marginInlineEnd: 0 }}
                >
                    <AuditOutlined style={{ marginRight: 4 }} />
                    Smoke Review {smokePendingCount == null ? '-' : smokePendingCount}
                </Tag>
                <span style={{ fontSize: 12, color: 'inherit' }}>
                    {smokePendingCount != null && smokePendingCount > 0
                        ? 'Smoke cases generated for added elements (Tag=ui-drift)'
                        : 'No smoke cases pending review'}
                </span>
                <Tooltip title="Open the Library page filtered by Tag=ui-drift to review smoke cases" placement="top">
                    <Button
                        size="small"
                        icon={<AuditOutlined />}
                        disabled={smokePendingCount == null || smokePendingCount === 0}
                        onClick={() => navigate('/library?tag=ui-drift')}
                    >
                        Review
                    </Button>
                </Tooltip>
            </Flex>
            {(driftRecoveryStatus === 'running' || driftRecoveryLogs.length > 0) && (
                <div
                    style={{
                        marginTop: 8,
                        padding: '6px 10px',
                        maxHeight: 140,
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
                    {driftRecoveryLogs.length > 0
                        ? driftRecoveryLogs.slice(-8).map((line, idx) => (
                              <div key={idx}>{line}</div>
                          ))
                        : 'Waiting for logs...'}
                </div>
            )}
            {driftRecoveryStatus !== '' && driftRecoveryStatus !== 'running' && (
                <div style={{ marginTop: 8 }}>
                    {driftRecoverySummary ? (
                        <Space size="small" wrap>
                            <Tag color="#52c41a">
                                Rerun Passed {driftRecoverySummary.rerun_passed ?? 0}
                            </Tag>
                            <Tag color="#ff4d4f">
                                Rerun Failed {driftRecoverySummary.rerun_failed ?? 0}
                            </Tag>
                            <Tag color="#1677ff">
                                Regenerated {driftRecoverySummary.regenerated ?? 0}
                            </Tag>
                            <Tag color="#faad14">
                                Smoke Review {driftRecoverySummary.smoke_review ?? 0}
                            </Tag>
                        </Space>
                    ) : (
                        <span style={{ fontSize: 12, color: 'inherit' }}>
                            {driftRecoveryStatus === 'success'
                                ? 'Completed (see logs)'
                                : `Task finished (${driftRecoveryStatus}, see logs)`}
                        </span>
                    )}
                </div>
            )}
        </Card>
    );
};

export default DriftRecoveryCard;
