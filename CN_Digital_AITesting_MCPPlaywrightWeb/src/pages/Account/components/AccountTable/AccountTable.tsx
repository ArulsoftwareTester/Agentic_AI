import React, { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { Table, Button, Space, message, Switch } from 'antd';
import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons';
import { CustomPagination } from '@/components/CustomPagination/CustomPagination';
import CustomModal from '@/components/CustomModal/CustomModal';
import AccountFormDrawer from '../AccountFormModal/AccountFormModal';
import { DeleteFormJsonAgentAccountSecret, GetFormJsonAgentAccountSecret, SaveFormJsonAgentAccountSecret } from '@/api/projectApi';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';
import styles from './AccountTable.module.less';

interface Account {
  id: string;
  accountName: string;
  roleId: string;
  description: string;
  homePageURL: string;
  isDefault: boolean;
  environmentId: string;
  secret: string;
  extensionSecret: string;
}

interface Environment {
  id: string;
  environmentName: string;
}

interface AccountTableProps {
  data: Account[];
  loading?: boolean;
  total?: number;
  pageSize?: number;
  current?: number;
  onChangePage?: (page: number, pageSize?: number) => void;
  refresh?: () => void;
  selectedEnvironment?: Environment | null;
}

const AccountTable: React.FC<AccountTableProps> = ({
  data,
  loading = false,
  total = 0,
  pageSize = 50,
  current = 1,
  onChangePage,
  refresh,
  selectedEnvironment,
}) => {
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [deleteModalVisible, setDeleteModalVisible] = useState(false);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<'single' | 'batch'>('single');
  const [currentDeleteRecord, setCurrentDeleteRecord] = useState<Account | null>(null);
  const [formDrawerVisible, setFormDrawerVisible] = useState(false);
  const [editingAccount, setEditingAccount] = useState<Account | null>(null);

  const tableViewportRef = useRef<HTMLDivElement>(null);
  const [tableBodyScrollY, setTableBodyScrollY] = useState<number>(() =>
    typeof window !== 'undefined' ? Math.max(160, window.innerHeight - 440) : 360
  );

  const measureTableBodyScroll = useCallback(() => {
    const vp = tableViewportRef.current;
    if (!vp) return;
    const tableRoot = vp.querySelector<HTMLElement>('.ai-testing-table');
    if (!tableRoot) return;
    const titleEl = tableRoot.querySelector<HTMLElement>('.ai-testing-table-title');
    const theadEl = tableRoot.querySelector<HTMLElement>('.ai-testing-table-thead');
    const chrome = (titleEl?.offsetHeight ?? 0) + (theadEl?.offsetHeight ?? 0) + 12;
    const y = Math.floor(vp.clientHeight - chrome);
    setTableBodyScrollY(Math.max(120, y));
  }, []);


  useLayoutEffect(() => {
    const vp = tableViewportRef.current;
    if (!vp) return undefined;
    const schedule = () => requestAnimationFrame(() => measureTableBodyScroll());
    schedule();
    const ro = new ResizeObserver(() => schedule());
    ro.observe(vp);
    window.addEventListener('resize', schedule);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', schedule);
    };
  }, [measureTableBodyScroll, data.length, selectedEnvironment?.environmentName]);


  const columns = [
    {
      title: 'Account Name',
      dataIndex: 'accountName',
      key: 'accountName',
      width: 200,
    },
    {
      title: 'Role',
      dataIndex: 'roleId',
      key: 'roleId',
      width: 150,
    },
    {
      title: 'Description',
      dataIndex: 'description',
      key: 'description',
      width: 300,
    },
    {
      title: 'Is Default Account',
      dataIndex: 'isDefault',
      key: 'isDefault',
      width: 180,
      render: (isDefault: boolean, record: Account) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Switch
            checked={isDefault}
            onChange={(checked) => handleSetDefault(record, checked)}
            size="small"
          />
          <span style={{ color: isDefault ? '#1890ff' : '#666' }}>
            As default account
          </span>
        </div>
      ),
    },
    {
      title: 'Operation',
      key: 'operation',
      fixed: 'right' as const,
      width: 150,
      render: (_: any, record: Account) => (
        <Space>
          <Button
            type="link"
            icon={<EditOutlined />}
            onClick={() => handleEdit(record)}
            style={{ color: '#006BD3' }}
          >
            Edit
          </Button>
          <Button
            type="link"
            icon={<DeleteOutlined />}
            onClick={() => handleDelete(record)}
            style={{ color: '#006BD3' }}
          >
            Delete
          </Button>
        </Space>
      ),
    },
  ];

  const handleSetDefault = async (record: Account, checked: boolean) => {
    try {
      const params = {
        id: record.id,
        accountName: record.accountName,
        roleId: record.roleId,
        description: record.description,
        homePageUrl: record.homePageURL,
        isDefault: checked,
        environmentId: record.environmentId,
        secret: record.secret,
        extensionSecret: record.extensionSecret,
      };
      
      await SaveFormJsonAgentAccountSecret(params);
      message.success('Updated successfully');
      refresh?.(); // 刷新列表
    } catch (error) {
      message.error('Failed to update');
      console.error('设置默认账号失败:', error);
    }
  };

  const handleEdit = async (record: Account) => {
    try {
      // 调用详情接口获取完整数据
      const response = await GetFormJsonAgentAccountSecret({ id: record.id });
      if (response.data && response.data.Tag === 1) {
        const detailData = response.data.Data;
        // 使用详情数据
        const fullAccountData = {
          id: detailData.Id || record.id,
          accountName: detailData.AccountName || record.accountName,
          roleId: detailData.RoleId || record.roleId,
          description: detailData.Description || record.description,
          homePageURL: detailData.HomePageURL || '',
          isDefault: detailData.IsDefault !== undefined ? detailData.IsDefault : record.isDefault,
          environmentId: detailData.EnvironmentId || record.environmentId,
          secret: detailData.Secret || record.secret,
          extensionSecret: detailData.ExtensionSecret || record.extensionSecret,
        };
        setEditingAccount(fullAccountData);
      } else {
        // 如果详情接口失败，使用列表数据
        setEditingAccount(record);
      }
    } catch (error) {
      console.error('获取账号详情失败:', error);
      // 如果详情接口失败，使用列表数据
      setEditingAccount(record);
    }
    setFormDrawerVisible(true);
  };

  const handleDelete = (record: Account) => {
    setCurrentDeleteRecord(record);
    setDeleteTarget('single');
    setDeleteModalVisible(true);
  };

  const handleAddAccount = () => {
    setEditingAccount(null);
    setFormDrawerVisible(true);
  };

  const handleDeleteSelected = () => {
    if (selectedRowKeys.length === 0) {
      message.warning('请选择要删除的账号');
      return;
    }
    setDeleteTarget('batch');
    setDeleteModalVisible(true);
  };

  // 执行删除操作
  const handleDeleteConfirm = async () => {
    setDeleteLoading(true);
    try {
      let ids: string;
      
      if (deleteTarget === 'single' && currentDeleteRecord) {
        ids = currentDeleteRecord.id.toString();
      } else {
        ids = selectedRowKeys.join(',');
      }

      const response = await DeleteFormJsonAgentAccountSecret({ ids });
      
      if (response.data && response.data.Tag === 1) {
        message.success('删除成功');
        setSelectedRowKeys([]); // 清空选中项
        refresh?.(); // 刷新数据
      } else {
        message.error(response.data?.Message || '删除失败');
      }
    } catch (error) {
      console.error('删除失败:', error);
      message.error('删除失败，请重试');
    } finally {
      setDeleteLoading(false);
      handleCloseDeleteModal();
    }
  };

  // 关闭删除确认弹框
  const handleCloseDeleteModal = () => {
    setDeleteModalVisible(false);
    setCurrentDeleteRecord(null);
  };

  // 关闭表单抽屉
  const handleCloseFormDrawer = () => {
    setFormDrawerVisible(false);
    setEditingAccount(null);
  };

  // 表单提交成功后的回调
  const handleFormSuccess = () => {
    refresh?.(); // 刷新数据
  };


  const rowSelection = {
    selectedRowKeys,
    onChange: (selectedRowKeys: React.Key[]) => {
      setSelectedRowKeys(selectedRowKeys);
    },
  };

  return (
    <div className={styles.accountTable}>
      {/* 头部操作栏 */}
      <div className={styles.tableHeader}>
        <div className={styles.envInfo}>
          <span className={styles.envLabel}>{selectedEnvironment?.environmentName || 'Dev'}</span>
        </div>
        <div>
          <Button
            shape="round"
            type="default"
            icon={<DeleteOutlined />}
            style={{ marginRight: 20 }}
            disabled={selectedRowKeys.length === 0}
            onClick={handleDeleteSelected}
          >
            Delete
          </Button>
          <Button
            type="primary"
            shape="round"
            icon={<PlusOutlined />}
            className={PRIMARY_CTA_GRADIENT_CLASS}
            style={primaryCtaButtonStyle}
            onClick={handleAddAccount}
          >
            Add Account
          </Button>
        </div>
      </div>

      <div ref={tableViewportRef} className={styles.tableViewport}>
        {/* 表格 */}
        <Table
          rowSelection={rowSelection}
          columns={columns}
          dataSource={data}
          loading={loading}
          rowKey="id"
          pagination={false}
          scroll={{ x: 1200, y: tableBodyScrollY }}
          className={styles.table}
          style={{ flex: 1, minHeight: 0, background: '#fff' }}
        />
      </div>

      {/* 分页 */}
      <div className={styles.paginationWrapper}>
        <CustomPagination
          current={current}
          pageSize={pageSize}
          total={total}
          onChange={onChangePage}
          className={styles.compactPagination}
        />
      </div>

      {/* 删除确认弹框 */}
      <CustomModal
        visible={deleteModalVisible}
        title="Really Detele？"
        content="The account will be deteled"
        onConfirm={handleDeleteConfirm}
        onCancel={handleCloseDeleteModal}
        confirmLoading={deleteLoading}
      />

      {/* 账号表单抽屉 */}
      <AccountFormDrawer
        open={formDrawerVisible}
        onClose={handleCloseFormDrawer}
        onSuccess={handleFormSuccess}
        editingAccount={editingAccount}
        environmentId={selectedEnvironment?.id}
      />
    </div>
  );
};

export default AccountTable;

