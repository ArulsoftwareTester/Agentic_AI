import React, { useState, useEffect } from 'react';
import { Button, Table, Space, message, Drawer, Tooltip, Modal, Empty } from 'antd';
import {
  InfoCircleOutlined,
  ReloadOutlined,
  CloudSyncOutlined,
} from '@ant-design/icons';
import styles from './index.module.less';

/**
 * ElementRegistryDrawer — shared Drawer shell for element-registry viewers
 * (Element Alias Dictionary, Element DNA Registry).
 *
 * Wave 4 Task 13 extraction. Both ListPages share the same structure:
 *   - Drawer with title + InfoCircleOutlined tooltip
 *   - Header (project label + optional "Reload from Disk" + "Refresh" + extra actions)
 *   - Optional meta bar (description returned by fetchList)
 *   - Optional arbitrary content before the table (e.g., filter row)
 *   - Table (columns / rowKey / pagination are page-specific)
 *   - Optional detail Modal (page provides detailRenderer)
 *
 * The shared component owns list / loading / meta / total / detailRecord state
 * and triggers `fetchList` whenever `visible`, `project`, or `refreshKey`
 * changes. Callers that need to force a refetch (e.g., after a filter change
 * or a CRUD mutation) increment `refreshKey`.
 */

export interface ElementRegistryDrawerHelpers<T> {
  /** Open the detail Modal with the given record. Passed to the columns
   *  render-prop so page-specific Action columns can trigger the modal. */
  showDetail: (record: T) => void;
}

export interface FetchListResult<T> {
  data?: T[];
  description?: string;
  total?: number;
}

export interface ElementRegistryDrawerProps<T> {
  visible: boolean;
  onClose: () => void;
  title: string;
  tooltipText: string;
  /** Project identifier shown in the header (and used as a fetch dependency). */
  project: string;
  /** Label prefix before the project value. Default "Project:". */
  projectLabel?: string;
  /** Fetches the list. The shared component stores `data`, `description`,
   *  and `total`. Throw to surface an error toast. */
  fetchList: () => Promise<FetchListResult<T>>;
  /** When provided, renders a "Reload from Disk" button that calls this
   *  handler before refetching. Throw to surface an error toast. */
  onReload?: () => Promise<void>;
  reloadTooltip?: string;
  /** Columns may be a plain array or a function of `{ showDetail }` so the
   *  Action column can open the detail Modal. */
  columns: any[] | ((helpers: ElementRegistryDrawerHelpers<T>) => any[]);
  rowKey: string | ((record: T) => string);
  /** Pass-through to Table.pagination. The shared component merges `total`
   *  from the latest fetch. Use `false` to disable pagination. */
  pagination?: any | false;
  scroll?: { x?: number };
  emptyText?: React.ReactNode;
  /** When provided, a detail Modal is rendered. The Action column should
   *  call `helpers.showDetail(record)` (via the columns render-prop). */
  detailRenderer?: (record: T) => React.ReactNode;
  detailTitle?: (record: T) => string;
  detailWidth?: number;
  /** Extra action buttons rendered before Reload/Refresh (e.g., "Add Alias"). */
  extraActions?: React.ReactNode;
  /** Arbitrary content rendered between the meta bar and the Table
   *  (e.g., a filter row). */
  beforeTable?: React.ReactNode;
  /** Change this value to trigger a refetch (e.g., after filter / page / CRUD
   *  state changes). The fetchList closure captured at that point is used. */
  refreshKey?: number | string;
  /** Optional override for the Drawer body className. Defaults to the shared
   *  module's `.elementRegistryDrawer`. */
  className?: string;
}

function ElementRegistryDrawer<T extends Record<string, any>>({
  visible,
  onClose,
  title,
  tooltipText,
  project,
  projectLabel = 'Project:',
  fetchList,
  onReload,
  reloadTooltip,
  columns,
  rowKey,
  pagination,
  scroll = { x: 1516 },
  emptyText,
  detailRenderer,
  detailTitle,
  detailWidth = 1115,
  extraActions,
  beforeTable,
  refreshKey,
  className,
}: ElementRegistryDrawerProps<T>) {
  const [list, setList] = useState<T[]>([]);
  const [loading, setLoading] = useState(false);
  const [reloadLoading, setReloadLoading] = useState(false);
  const [meta, setMeta] = useState('');
  const [total, setTotal] = useState(0);
  const [detailRecord, setDetailRecord] = useState<T | null>(null);

  const doFetchList = async () => {
    if (!project) {
      setList([]);
      setMeta('');
      setTotal(0);
      return;
    }
    setLoading(true);
    try {
      const result = await fetchList();
      const data = result?.data;
      setList(Array.isArray(data) ? data : []);
      setMeta(result?.description || '');
      setTotal(result?.total ?? (Array.isArray(data) ? data.length : 0));
    } catch (e: any) {
      setList([]);
      setMeta('');
      setTotal(0);
      message.error(e?.message || 'Load error');
    } finally {
      setLoading(false);
    }
  };

  // Refetch when the drawer opens, when the project changes, or when the
  // caller bumps refreshKey (e.g., after a filter / CRUD change). fetchList
  // is intentionally omitted from deps: its closure is captured at the time
  // refreshKey changes, which is exactly when the caller wants a refetch.
  useEffect(() => {
    if (visible) {
      doFetchList();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, project, refreshKey]);

  const handleReload = async () => {
    if (!onReload) return;
    setReloadLoading(true);
    try {
      await onReload();
      await doFetchList();
    } catch (e: any) {
      message.error(e?.message || 'Reload error');
    } finally {
      setReloadLoading(false);
    }
  };

  const showDetail = (record: T) => {
    setDetailRecord(record);
  };

  const resolvedColumns =
    typeof columns === 'function'
      ? columns({ showDetail })
      : columns;

  const mergedPagination =
    pagination === false ? false : { total, ...pagination };

  return (
    <Drawer
      title={
        <Space>
          <span>{title}</span>
          <Tooltip title={tooltipText} placement="bottomLeft">
            <InfoCircleOutlined style={{ color: '#1677ff', cursor: 'help' }} />
          </Tooltip>
        </Space>
      }
      open={visible}
      onClose={onClose}
      placement="right"
      width={1459}
      destroyOnHidden
      className={className || styles.elementRegistryDrawer}
    >
      <div className={styles.header}>
        <div className={styles.title}>
          {projectLabel} {project || '-'}
        </div>
        <div className={styles.actions}>
          {extraActions}
          {onReload && (
            <Tooltip
              title={
                reloadTooltip ||
                'Clear the in-memory cache and re-read from disk.'
              }
            >
              <Button
                icon={<CloudSyncOutlined />}
                onClick={handleReload}
                loading={reloadLoading}
              >
                Reload from Disk
              </Button>
            </Tooltip>
          )}
          <Button
            icon={<ReloadOutlined />}
            onClick={doFetchList}
            loading={loading}
          >
            Refresh
          </Button>
        </div>
      </div>

      {meta && <div className={styles.metaBar}>{meta}</div>}

      {beforeTable}

      <Table
        columns={resolvedColumns}
        dataSource={list}
        rowKey={rowKey}
        loading={loading}
        size="small"
        scroll={scroll}
        pagination={mergedPagination}
        locale={
          emptyText
            ? { emptyText: <Empty description={emptyText} /> }
            : undefined
        }
      />

      {detailRenderer && (
        <Modal
          title={
            detailRecord && detailTitle
              ? detailTitle(detailRecord)
              : `${title} Detail`
          }
          open={!!detailRecord}
          onCancel={() => setDetailRecord(null)}
          footer={null}
          width={detailWidth}
          destroyOnHidden
          className={styles.detailModal}
        >
          {detailRecord && detailRenderer(detailRecord)}
        </Modal>
      )}
    </Drawer>
  );
}

export default ElementRegistryDrawer;
