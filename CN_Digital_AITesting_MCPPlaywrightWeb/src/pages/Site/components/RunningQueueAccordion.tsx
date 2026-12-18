import React from 'react';
import { Table, Button } from 'antd';
import {
    CaretRightOutlined,
    StopOutlined,
    RedoOutlined,
    DownOutlined,
    ExclamationCircleOutlined,
} from '@ant-design/icons';
import type { RunningQueueItem, RowSelection } from '../types';

interface Props {
    styles: Record<string, string>;
    isExpanded: boolean;
    setIsExpanded: (v: boolean) => void;
    runningCount: number;
    totalCount: number;
    isLoading: boolean;
    isError: boolean;
    data: RunningQueueItem[];
    columns: any[];
    rowSelection: RowSelection<RunningQueueItem>;
    selectedQueueRowKeys: any[];
    onForceRun: () => void;
    onCancelRun: () => void;
    onRefresh: () => void;
}

const RunningQueueAccordion: React.FC<Props> = ({
    styles, isExpanded, setIsExpanded,
    runningCount, totalCount, isLoading, isError,
    data, columns, rowSelection, selectedQueueRowKeys,
    onForceRun, onCancelRun, onRefresh,
}) => {
    return (
        <div
            id="fixed-box"
            data-expanded={isExpanded ? 'true' : 'false'}
            className={styles.accordionContainer}
            style={{
                height: isExpanded ? '60vh' : 'auto',
                maxHeight: isExpanded ? '500px' : '48px',
            }}
        >
            <div className={styles.accordionHeader} onClick={() => setIsExpanded(!isExpanded)}>
                <div className={styles.accordionTitle}>
                    <span>
                        Running Queue <span className="count">{runningCount}</span>/{totalCount}
                    </span>
                    <div className="running-queue-actions" style={{ display: 'flex', gap: 8 }}>
                        <Button type="link" size="small" icon={<CaretRightOutlined />}
                            onClick={(e) => { e.stopPropagation(); onForceRun(); }}
                            disabled={selectedQueueRowKeys.length === 0}>
                            Force run
                        </Button>
                        <Button type="link" size="small" icon={<StopOutlined />}
                            onClick={onCancelRun} disabled={selectedQueueRowKeys.length === 0}>
                            Force Cancel
                        </Button>
                        <Button type="link" size="small" icon={<RedoOutlined />}
                            onClick={(e) => { e.stopPropagation(); onRefresh(); }}>
                            Refresh
                        </Button>
                        <DownOutlined style={{
                            transition: 'transform 0.3s',
                            transform: `rotate(${isExpanded ? '0deg' : '180deg'})`,
                        }} />
                    </div>
                </div>
            </div>

            <div className={styles.accordionContent} style={{
                maxHeight: isExpanded ? '100%' : '0',
                opacity: isExpanded ? 1 : 0,
                padding: isExpanded ? '16px' : '0 16px',
            }}>
                <div style={{ color: '#006BD3', marginBottom: 12 }}>
                    <ExclamationCircleOutlined /> The locked script will not generate new scripts.
                </div>
                {isLoading ? (
                    <div style={{ padding: 20, textAlign: 'center' }}>Loading...</div>
                ) : isError ? (
                    <div style={{ padding: 20, color: 'red', textAlign: 'center' }}>Failed to load queue data</div>
                ) : (
                    <Table
                        columns={columns}
                        dataSource={data}
                        rowKey="Id"
                        bordered
                        className={styles.runningQueueTable}
                        scroll={{ y: 'calc(100% - 60px)' }}
                        pagination={false}
                        rowSelection={rowSelection}
                    />
                )}
            </div>
        </div>
    );
};

export default RunningQueueAccordion;
