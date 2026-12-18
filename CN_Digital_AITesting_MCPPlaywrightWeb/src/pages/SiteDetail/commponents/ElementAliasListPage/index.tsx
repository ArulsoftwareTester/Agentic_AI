import React, { useState } from 'react';
import { Button, Input, Tag, Space, message, Modal, Tooltip } from 'antd';
import {
  PlusOutlined,
  EditOutlined,
  DeleteOutlined,
} from '@ant-design/icons';
import {
  getElementAliasList,
  deleteElementAlias,
  type ElementAliasDictionaryEntity,
  type ElementAliasListParam,
} from '@/api/elementAliasApi';
import ElementAliasDialog from '../ElementAliasDialog';
import ElementRegistryDrawer from '../ElementRegistryDrawer';
import styles from './index.module.less';

interface IProps {
  projectId: string;
  visible: boolean;
  onClose: () => void;
}

/**
 * ElementAliasListPage — Element Alias Dictionary (EAD) list manager (P2).
 *
 * Features:
 *   1. List EAD records for the current project (paginated + filtered).
 *   2. Create / edit / delete (soft delete).
 *   3. Show confidence (IsManual + SuccessCount), source, hit stats.
 *
 * Wave 4 Task 13: the Drawer / header / Table shell is now provided by
 * ElementRegistryDrawer. This file keeps the alias-specific filter row,
 * pagination, CRUD actions, and ElementAliasDialog. A `refreshKey` counter
 * forces a refetch after Search / pagination / CRUD mutations.
 */
const ElementAliasListPage: React.FC<IProps> = ({ projectId, visible, onClose }) => {
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState(20);
  const [filter, setFilter] = useState({ Alias: '', ActualLabel: '', Context: '', Source: '' });
  const [dialogVisible, setDialogVisible] = useState(false);
  const [editId, setEditId] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const handleAdd = () => {
    setEditId(null);
    setDialogVisible(true);
  };

  const handleEdit = (record: ElementAliasDictionaryEntity) => {
    setEditId(record.Id || null);
    setDialogVisible(true);
  };

  const handleDelete = (record: ElementAliasDictionaryEntity) => {
    Modal.confirm({
      title: 'Confirm Delete',
      content: `Are you sure to delete alias "${record.Alias}"?`,
      onOk: async () => {
        try {
          await deleteElementAlias(record.Id || '');
          // axios interceptor already rejects when Tag !== 1,
          // so reaching here means success.
          message.success('Deleted successfully');
          setRefreshKey((k) => k + 1);
        } catch (e: any) {
          message.error(e?.message || 'Delete error');
        }
      },
    });
  };

  const handleDialogSuccess = () => {
    setDialogVisible(false);
    setEditId(null);
    setRefreshKey((k) => k + 1);
  };

  const handleSearch = () => {
    setPage(1);
    setRefreshKey((k) => k + 1);
  };

  const columns = [
    {
      title: 'Alias',
      dataIndex: 'Alias',
      key: 'Alias',
      width: 180,
      ellipsis: true,
    },
    {
      title: 'Actual Label',
      dataIndex: 'ActualLabel',
      key: 'ActualLabel',
      width: 200,
      ellipsis: true,
    },
    {
      title: 'Context',
      dataIndex: 'Context',
      key: 'Context',
      width: 160,
      ellipsis: true,
      render: (v: string) => v || '-',
    },
    {
      title: 'Confidence',
      key: 'confidence',
      width: 110,
      render: (_: any, record: ElementAliasDictionaryEntity) => {
        if (record.IsManual === 1 && (record.SuccessCount ?? 0) >= 1) {
          return <Tag color="green">High (Manual+Verified)</Tag>;
        }
        if (record.IsManual === 0 && (record.SuccessCount ?? 0) >= 3 && (record.HitCount ?? 0) >= 3) {
          return <Tag color="blue">Medium (Auto×3)</Tag>;
        }
        if (record.IsManual === 1) {
          return <Tag color="cyan">Manual (Pending)</Tag>;
        }
        return <Tag color="orange">Low (Log only)</Tag>;
      },
    },
    {
      title: 'Source',
      dataIndex: 'Source',
      key: 'Source',
      width: 100,
      render: (v: string) => {
        if (v === 'manual') return <Tag>Manual</Tag>;
        if (v === 'auto_learn') return <Tag color="purple">Auto</Tag>;
        return v || '-';
      },
    },
    {
      title: 'Hit/Success/Fail',
      key: 'stats',
      width: 130,
      render: (_: any, record: ElementAliasDictionaryEntity) => (
        <span>
          {record.HitCount ?? 0} / {record.SuccessCount ?? 0} / {record.FailureCount ?? 0}
        </span>
      ),
    },
    {
      title: 'Action',
      key: 'action',
      width: 120,
      fixed: 'right' as const,
      render: (_: any, record: ElementAliasDictionaryEntity) => (
        <Space size="small">
          <Button
            type="link"
            size="small"
            icon={<EditOutlined />}
            onClick={() => handleEdit(record)}
          >
            Edit
          </Button>
          <Button
            type="link"
            size="small"
            danger
            icon={<DeleteOutlined />}
            onClick={() => handleDelete(record)}
          >
            Delete
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <>
      <ElementRegistryDrawer<ElementAliasDictionaryEntity>
        visible={visible}
        onClose={onClose}
        title="Element Alias Dictionary"
        tooltipText="Assists element location only for click/fill/select actions. NOT applied to verify steps (would mask UI text-change bugs). EAD hard-overrides IntentHint.Label when alias is matched."
        project={projectId}
        projectLabel="Project ID:"
        fetchList={async () => {
          const param: ElementAliasListParam = {
            ProjectId: projectId,
            Alias: filter.Alias || undefined,
            ActualLabel: filter.ActualLabel || undefined,
            Context: filter.Context || undefined,
            Source: filter.Source || undefined,
            Page: page,
            Rows: rows,
          };
          const res: any = await getElementAliasList(param);
          const body = res?.data;
          if (body?.Tag === 1) {
            const payload = body.Data;
            if (Array.isArray(payload)) {
              return { data: payload, total: payload.length };
            }
            if (payload?.list) {
              return {
                data: payload.list,
                total: payload.total || payload.list.length,
              };
            }
            return { data: [], total: 0 };
          }
          throw new Error(body?.Message || 'Load failed');
        }}
        refreshKey={refreshKey}
        columns={columns}
        rowKey="Id"
        pagination={{
          current: page,
          pageSize: rows,
          showSizeChanger: true,
          showTotal: (t: number) => `Total ${t}`,
          onChange: (p: number, r: number) => {
            setPage(p);
            setRows(r);
            setRefreshKey((k) => k + 1);
          },
        }}
        extraActions={
          <Tooltip title="Create an alias mapping for click/fill/select element location only">
            <Button type="primary" icon={<PlusOutlined />} onClick={handleAdd}>
              Add Alias
            </Button>
          </Tooltip>
        }
        beforeTable={
          <div className={styles.filterRow}>
            <Input
              placeholder="Alias"
              value={filter.Alias}
              onChange={(e) => setFilter({ ...filter, Alias: e.target.value })}
              style={{ width: 160 }}
              allowClear
            />
            <Input
              placeholder="ActualLabel"
              value={filter.ActualLabel}
              onChange={(e) => setFilter({ ...filter, ActualLabel: e.target.value })}
              style={{ width: 180 }}
              allowClear
            />
            <Input
              placeholder="Context"
              value={filter.Context}
              onChange={(e) => setFilter({ ...filter, Context: e.target.value })}
              style={{ width: 160 }}
              allowClear
            />
            <Button
              type="primary"
              onClick={handleSearch}
              style={{ background: '#1677ff', borderColor: '#1677ff', color: '#fff' }}
            >
              Search
            </Button>
          </div>
        }
      />
      <ElementAliasDialog
        visible={dialogVisible}
        projectId={projectId}
        editId={editId}
        onCancel={() => { setDialogVisible(false); setEditId(null); }}
        onSuccess={handleDialogSuccess}
      />
    </>
  );
};

export default ElementAliasListPage;
