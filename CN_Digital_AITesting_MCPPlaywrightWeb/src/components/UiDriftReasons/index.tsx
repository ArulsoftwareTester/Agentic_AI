/**
 * UiDriftReasons — page-level "why did the UI change" panel.
 *
 * Reads the drift-report rows the last census diff persisted
 * (GET /TestCase/GetUiDriftReports — read-only, never triggers a re-probe)
 * and groups them by PageName so the user sees, per page, which elements
 * were Added / Removed / Changed and why. Used by:
 *   - Library page: shown when the "Legacy Drift" chip filter is active.
 *   - Suite page (Site.tsx): rendered inside the UI Drift Recovery drawer
 *     so the drawer explains the drift behind the pending-recovery count.
 */
import { Collapse, Empty, Spin, Tag } from 'antd';
import { useMemo } from 'react';
import { useQuery } from 'react-query';
import { getUiDriftReports, type UiDriftReportItem } from '@/api/projectApi';

const CHANGE_TYPE_COLOR: Record<string, string> = {
    Added: 'green',
    Removed: 'red',
    Changed: 'blue',
};

interface UiDriftReasonsProps {
    projectId: string;
    style?: React.CSSProperties;
}

const UiDriftReasons = ({ projectId, style }: UiDriftReasonsProps) => {
    const { data, isLoading } = useQuery(
        ['UiDriftReports', projectId],
        () => getUiDriftReports({ projectId, top: 200 }),
        { refetchOnWindowFocus: false }
    );

    const rows: UiDriftReportItem[] = Array.isArray(data?.data?.Data) ? data.data.Data : [];

    // Group rows by page (insertion order = newest diff first), so each page
    // renders as one collapsible section with its element changes inside.
    const byPage = useMemo(() => {
        const map = new Map<string, UiDriftReportItem[]>();
        rows.forEach((row) => {
            const page = (row.PageName || 'Unknown page').trim();
            if (!map.has(page)) {
                map.set(page, []);
            }
            map.get(page)!.push(row);
        });
        return Array.from(map.entries());
    }, [rows]);

    const latestDetectedAt = rows.length > 0 ? rows[0].DetectedAt : '';

    return (
        <div
            style={{
                border: '1px solid #e5e7eb',
                borderRadius: 8,
                padding: '10px 12px',
                background: '#fafafa',
                ...style,
            }}
        >
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                <span style={{ fontWeight: 600, fontSize: 13 }}>Page Change Reasons</span>
                {rows.length > 0 && (
                    <Tag style={{ borderRadius: 10, marginInlineEnd: 0 }}>
                        {rows.length} change{rows.length === 1 ? '' : 's'} · {byPage.length} page{byPage.length === 1 ? '' : 's'}
                    </Tag>
                )}
                {latestDetectedAt && (
                    <span style={{ fontSize: 12, color: '#8c8c8c' }}>
                        detected {new Date(latestDetectedAt).toLocaleString()}
                    </span>
                )}
            </div>
            {isLoading ? (
                <div style={{ textAlign: 'center', padding: '12px 0' }}>
                    <Spin size="small" />
                </div>
            ) : rows.length === 0 ? (
                <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description="No page-level change records yet (they are written by the last census diff)"
                />
            ) : (
                <Collapse
                    size="small"
                    items={byPage.map(([page, items]) => ({
                        key: page,
                        label: (
                            <span>
                                <span style={{ fontWeight: 500 }}>{page}</span>
                                <Tag
                                    color={items.some(i => CHANGE_TYPE_COLOR[i.ChangeType]) ? undefined : 'default'}
                                    style={{ borderRadius: 10, marginLeft: 8 }}
                                >
                                    {items.length} change{items.length === 1 ? '' : 's'}
                                </Tag>
                            </span>
                        ),
                        children: (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                                {items.map(item => (
                                    <div key={String(item.Id)} style={{ display: 'flex', gap: 8, alignItems: 'baseline' }}>
                                        <Tag
                                            color={CHANGE_TYPE_COLOR[(item.ChangeType || '').trim()] || 'default'}
                                            style={{ borderRadius: 10, marginInlineEnd: 0, flexShrink: 0 }}
                                        >
                                            {(item.ChangeType || 'Changed').trim()}
                                        </Tag>
                                        <div style={{ fontSize: 12, lineHeight: '18px' }}>
                                            <span style={{ fontWeight: 500 }}>{item.ElementLabel || '(unlabeled element)'}</span>
                                            {item.Detail ? <span style={{ color: '#595959' }}> — {item.Detail}</span> : null}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        ),
                    }))}
                />
            )}
        </div>
    );
};

export default UiDriftReasons;
