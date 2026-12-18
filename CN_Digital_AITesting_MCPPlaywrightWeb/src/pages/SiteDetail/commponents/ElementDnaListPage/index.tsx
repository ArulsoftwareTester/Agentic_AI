import React from 'react';
import { Tag, Collapse, Button, message } from 'antd';
import { EyeOutlined } from '@ant-design/icons';
import {
  getElementDnaList,
  reloadElementDna,
  type DnaElement,
} from '@/api/elementDnaApi';
import ElementRegistryDrawer from '../ElementRegistryDrawer';
import styles from './index.module.less';

interface IProps {
  /** Project name stem used by the DNA YAML (e.g. "testing_coworker").
   *  Defaults to "testing_coworker" when not provided (single-project setup). */
  project?: string;
  visible: boolean;
  onClose: () => void;
}

/**
 * ElementDnaListPage — Element DNA (Dynamic Natural Anchor) Registry viewer.
 *
 * DNA is a read-only catalog of static localization strategy chains for
 * dynamic-text controls. The YAML files are maintained by humans on disk; this
 * UI only lists and inspects entries. Use "Reload from Disk" to pick up YAML
 * edits without restarting the backend.
 *
 * Wave 4 Task 13: the Drawer / header / Table / detail-Modal shell is now
 * provided by ElementRegistryDrawer. This file keeps only the DNA-specific
 * columns, detail renderer, and API wiring. Nested fields (strategies /
 * params_schema / dom_signature / maintenance) are shown in the detail Modal
 * via the `detailRenderer` prop using Collapse panels with formatted JSON.
 */
const ElementDnaListPage: React.FC<IProps> = ({ project = 'testing_coworker', visible, onClose }) => {
  const renderConfidence = (v?: number | string) => {
    if (v == null) return <span>-</span>;
    // YamlDotNet may deserialize 0.9 as string "0.9" in Dictionary<string, object>.
    // Coerce to number defensively before calling toFixed / numeric comparisons.
    const num = typeof v === 'number' ? v : Number(v);
    if (isNaN(num)) return <span>-</span>;
    let color = 'red';
    if (num >= 0.9) color = 'green';
    else if (num >= 0.7) color = 'blue';
    else if (num >= 0.5) color = 'orange';
    return <Tag color={color}>{num.toFixed(2)}</Tag>;
  };

  const renderJson = (obj: any) => (
    <pre className={styles.jsonBlock}>{JSON.stringify(obj, null, 2)}</pre>
  );

  const columns = ({ showDetail }: { showDetail: (record: DnaElement) => void }) => [
    {
      title: 'ID',
      dataIndex: 'id',
      key: 'id',
      width: 180,
      ellipsis: true,
      render: (v: string) => (
        <span style={{ fontFamily: 'monospace' }}>{v || '-'}</span>
      ),
    },
    {
      title: 'Description',
      dataIndex: 'description',
      key: 'description',
      width: 220,
      ellipsis: true,
      render: (v: string) => v || '-',
    },
    {
      title: 'Component Type',
      dataIndex: 'component_type',
      key: 'component_type',
      width: 200,
      ellipsis: true,
      render: (v: string) => (v ? <Tag>{v}</Tag> : '-'),
    },
    {
      title: 'Confidence',
      dataIndex: 'confidence',
      key: 'confidence',
      width: 110,
      render: (v: number | string) => renderConfidence(v),
    },
    {
      title: 'Strategies',
      key: 'strategies',
      width: 100,
      align: 'center' as const,
      render: (_: any, record: DnaElement) => {
        const count = record.localization_strategies?.length ?? 0;
        return <Tag color={count > 0 ? 'purple' : 'default'}>{count}</Tag>;
      },
    },
    {
      title: 'Needs Review',
      dataIndex: 'needs_human_review',
      key: 'needs_human_review',
      width: 110,
      align: 'center' as const,
      render: (v: boolean) =>
        v ? <Tag color="red">Yes</Tag> : <Tag color="green">No</Tag>,
    },
    {
      title: 'Last Verified',
      key: 'last_verified',
      width: 130,
      render: (_: any, record: DnaElement) =>
        record.maintenance?.last_verified || '-',
    },
    {
      title: 'Action',
      key: 'action',
      width: 220,
      fixed: 'right' as const,
      render: (_: any, record: DnaElement) => (
        <Button
          type="link"
          size="small"
          icon={<EyeOutlined />}
          onClick={() => showDetail(record)}
        >
          Detail
        </Button>
      ),
    },
  ];

  const detailRenderer = (element: DnaElement) => {
    const detailItems = [
      {
        key: 'strategies',
        label: `Localization Strategies (${element.localization_strategies?.length ?? 0})`,
        children: element.localization_strategies?.length ? (
          renderJson(element.localization_strategies)
        ) : (
          <span className={styles.emptyHint}>No strategies defined</span>
        ),
      },
      {
        key: 'dom',
        label: 'DOM Signature',
        children: element.dom_signature ? (
          renderJson(element.dom_signature)
        ) : (
          <span className={styles.emptyHint}>No DOM signature</span>
        ),
      },
      {
        key: 'params',
        label: 'Params Schema',
        children:
          element.params_schema &&
          Object.keys(element.params_schema).length ? (
            renderJson(element.params_schema)
          ) : (
            <span className={styles.emptyHint}>No params schema</span>
          ),
      },
      {
        key: 'maintenance',
        label: 'Maintenance',
        children: element.maintenance ? (
          renderJson(element.maintenance)
        ) : (
          <span className={styles.emptyHint}>No maintenance info</span>
        ),
      },
    ];

    return (
      <div className={styles.detailBody}>
        <div className={styles.detailSummary}>
          <div className={styles.summaryItem}>
            <span className={styles.summaryLabel}>ID:</span>
            <span style={{ fontFamily: 'monospace' }}>{element.id}</span>
          </div>
          <div className={styles.summaryItem}>
            <span className={styles.summaryLabel}>Component Type:</span>
            <span>{element.component_type || '-'}</span>
          </div>
          <div className={styles.summaryItem}>
            <span className={styles.summaryLabel}>Confidence:</span>
            {renderConfidence(element.confidence)}
          </div>
          <div className={styles.summaryItem}>
            <span className={styles.summaryLabel}>Needs Review:</span>
            {element.needs_human_review ? (
              <Tag color="red">Yes</Tag>
            ) : (
              <Tag color="green">No</Tag>
            )}
          </div>
          <div className={styles.summaryItem}>
            <span className={styles.summaryLabel}>Fallback EAD Alias:</span>
            <span>{element.fallback_ead_alias || '-'}</span>
          </div>
        </div>

        {element.description && (
          <div className={styles.detailSection}>
            <div className={styles.sectionLabel}>Description</div>
            <div className={styles.sectionText}>{element.description}</div>
          </div>
        )}

        <Collapse
          defaultActiveKey={['strategies']}
          className={styles.detailCollapse}
          items={detailItems}
        />
      </div>
    );
  };

  return (
    <ElementRegistryDrawer<DnaElement>
      visible={visible}
      onClose={onClose}
      title="Element DNA Registry"
      tooltipText="DNA (Dynamic Natural Anchor) stores static localization strategy chains for dynamic-text controls. Read-only — edit the YAML files on disk, then click 'Reload from Disk'."
      project={project}
      projectLabel="Project:"
      fetchList={async () => {
        const res: any = await getElementDnaList(project);
        const body = res?.data;
        if (body?.Tag === 1) {
          return {
            data: Array.isArray(body.Data) ? body.Data : [],
            description: body.Description || '',
          };
        }
        throw new Error(body?.Message || 'Load failed');
      }}
      onReload={async () => {
        const res: any = await reloadElementDna();
        const body = res?.data;
        if (body?.Tag === 1) {
          message.success(body.Message || 'DNA cache reloaded from disk');
        } else {
          throw new Error(body?.Message || 'Reload failed');
        }
      }}
      reloadTooltip="Clear the in-memory cache and re-read the YAML files from disk. Use after editing the YAML to pick up changes without restarting the backend."
      columns={columns}
      rowKey="id"
      pagination={false}
      emptyText={project ? 'No DNA entries' : 'Select a project first'}
      detailRenderer={detailRenderer}
      detailTitle={(record) => `DNA Detail — ${record.id}`}
    />
  );
};

export default ElementDnaListPage;
