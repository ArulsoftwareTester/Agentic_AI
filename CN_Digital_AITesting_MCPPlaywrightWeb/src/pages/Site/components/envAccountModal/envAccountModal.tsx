import './envAccountModal.less';
import React, { useState, useEffect } from 'react';
import { Modal, Radio, Button, message, Spin, Table } from 'antd';
import { ExportOutlined, CloseOutlined } from '@ant-design/icons';
import { useQuery } from 'react-query';
import { useNavigate } from 'react-router-dom';
import { GetListJsonEnvironment, GetPageListJsonAgentAccountSecret } from '@/api/projectApi';

interface Environment {
  id: string;
  environmentName: string;
  description: string;
  targetServerURL: string;
  isDefault: boolean;
}

interface Account {
  id: string;
  accountName: string;
  roleId: string;
  description: string;
  isDefault: boolean;
  environmentId: string;
}

interface EnvAccountModalProps {
  visible: boolean;
  onClose: () => void;
  onConfirm: (environmentId: string, environmentName: string, accountIds: string[]) => void;
  initialEnvironmentId?: string;
  initialAccountIds?: string[];
}

const EnvAccountModal: React.FC<EnvAccountModalProps> = ({
  visible,
  onClose,
  onConfirm,
  initialEnvironmentId,
  initialAccountIds = [],
}) => {
  const navigate = useNavigate();
  const [selectedEnvironmentId, setSelectedEnvironmentId] = useState<string>(initialEnvironmentId || '');
  const [selectedAccountIds, setSelectedAccountIds] = useState<string[]>(initialAccountIds);
  const [accountCount, setAccountCount] = useState<number>(0); // 新增：账号数量状态

  // 获取项目ID
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 获取环境列表
  const { data: envData, isLoading: isEnvLoading } = useQuery(
    ['environmentList'],
    async () => {
      const response = await GetListJsonEnvironment({
        projectId: getSelectedProject()
      });
      return response.data;
    },
    {
      enabled: visible,
    }
  );

  // 将接口返回的数据映射为 Environment 类型数组
  const environments: Environment[] = Array.isArray(envData?.Data)
    ? envData.Data.map((item: any) => ({
      id: item.Id,
      environmentName: item.EnvironmentName || '',
      isDefault: item.IsDefault || false,
      targetServerURL: item.TargetServerURL || '',
      description: item.Description || ''
    }))
    : [];

  // 获取账号列表
  const { data: accountData, isLoading: isAccountLoading } = useQuery(
    ['accountListForModal', selectedEnvironmentId],
    async () => {
      if (!selectedEnvironmentId) return { data: [], total: 0 };

      const response = await GetPageListJsonAgentAccountSecret({
        pageSize: 1000,
        pageIndex: 1,
        environmentId: selectedEnvironmentId,
      });
      return { data: response.data?.Data || [], total: response.data?.Total || 0 };
    },
    {
      enabled: visible && !!selectedEnvironmentId,
    }
  );

  // 将接口返回的数据映射为 Account 类型数组
  const accounts: Account[] = Array.isArray(accountData?.data)
    ? accountData.data.map((item: any) => ({
      id: item.Id,
      accountName: item.AccountName || '',
      isDefault: item.IsDefault || false,
      environmentId: item.EnvironmentId || '',
      roleId: item.RoleId || '',
      description: item.Description || '',
    }))
    : [];

  // 初始化选中的环境和账号 - 修改：自动加载第一个环境的账号
  useEffect(() => {
    if (visible && environments.length > 0) {
      const defaultEnvId = initialEnvironmentId || environments[0].id;
      setSelectedEnvironmentId(defaultEnvId);

      // 如果环境发生变化，重置账号选择
      if (selectedEnvironmentId !== defaultEnvId) {
        setSelectedAccountIds([]);
        setAccountCount(0);
      }
    }
  }, [visible, environments.length, initialEnvironmentId]);

  // 自动加载当前环境的所有账号
  useEffect(() => {
    if (visible && selectedEnvironmentId && accounts.length > 0) {
      const allAccountIds = accounts.map(account => account.id);
      setSelectedAccountIds(allAccountIds);
      setAccountCount(accounts.length);

      // 如果需要，可以在这里添加一个提示
      console.log(`Auto-loaded ${accounts.length} accounts for environment ${selectedEnvironmentId}`);
    } else if (visible && selectedEnvironmentId && !isAccountLoading) {
      // 如果没有账号，清空状态
      setSelectedAccountIds([]);
      setAccountCount(0);
    }
  }, [visible, selectedEnvironmentId, accounts.length, isAccountLoading]);

  const handleEnvironmentChange = (e: any) => {
    const newEnvId = e.target.value;
    setSelectedEnvironmentId(newEnvId);
    // 切换环境时清空已选账号，useEffect会自动重新加载
    setSelectedAccountIds([]);
    setAccountCount(0);
  };

  // 禁用账号选择变化
  const handleAccountSelectionChange = () => {
    message.info('All accounts are automatically selected for this environment');
  };

  const handleConfirm = () => {
    if (!selectedEnvironmentId) {
      message.warning('Please select an environment');
      return;
    }

    const selectedEnv = environments.find(env => env.id === selectedEnvironmentId);
    const environmentName = selectedEnv?.environmentName || 'UAT';

    try {
      sessionStorage.setItem('selectedEnvironmentId', selectedEnvironmentId);
      sessionStorage.setItem('selectedEnvironmentName', environmentName);
      sessionStorage.setItem('selectedAccountIds', JSON.stringify(selectedAccountIds));
      sessionStorage.setItem('accountCount', accountCount.toString()); // 保存账号数量
    } catch (e) {
      console.error('Failed to save selection to sessionStorage:', e);
      message.error('Failed to save environment/account selection.');
      return;
    }

    // 使用自动选择的账号ID进行确认
    onConfirm(selectedEnvironmentId, environmentName, selectedAccountIds);
    message.success('Environment and accounts updated successfully');
    onClose();
  };

  const handleCancel = () => {
    onClose();
  };

  const handleGoSetting = () => {
    onClose(); // 先关闭弹窗
    navigate('/account'); // 跳转到Account页面
  };

  return (
    <Modal
      title={null}
      open={visible}
      onCancel={handleCancel}
      footer={null}
      width={1200}
      closeIcon={<CloseOutlined />}
      className="envAccountModal"
      styles={{
        content: { overflow: 'hidden' },
        body: { overflow: 'hidden', maxHeight: 'none' },
      }}
    >
      <div className="modalHeader">
        <h2>Choose Environment & Accounts</h2>
        <div className="modalHeaderRight">
          <span>If no environment or account is available?</span>
          <Button type="link" icon={<ExportOutlined />} onClick={handleGoSetting} className='goSettingBtn'>
            Go setting
          </Button>
        </div>
      </div>

      <div className="modalContent">
        <div className="selectedInfo">
          <div className="selectedItem">
            <span className="label">Selected Environment:</span>
            <span className="value">
              {environments.find(env => env.id === selectedEnvironmentId)?.environmentName || 'None'}
            </span>
          </div>
          <div className="selectedItem">
            <span className="label">Selected Accounts:</span>
            <span className="value">
              {accountCount > 0
                ? `All accounts (${accountCount}) are automatically selected`
                : 'None'}
            </span>
          </div>
        </div>

        <div className="mainContent">
          {/* Left: Environment Selection */}
          <div className="environmentSection">
            {isEnvLoading ? (
              <div style={{ textAlign: 'center', padding: '40px' }}>
                <Spin />
              </div>
            ) : (
              <Radio.Group
                value={selectedEnvironmentId}
                onChange={handleEnvironmentChange}
                className="envRadioGroup"
              >
                {environments.map((env) => (
                  <div key={env.id} className={`envItem ${selectedEnvironmentId === env.id ? 'selected' : ''}`}>
                    <Radio value={env.id}>
                      <div className="envItemContent">
                        {env.isDefault && <span className="defaultBadge">Default environment</span>}
                        <div className="envName">{env.environmentName}</div>
                        <div className="envLabel">{env.description}</div>
                        <div className="envUrl">{env.targetServerURL}</div>
                      </div>
                    </Radio>
                  </div>
                ))}
              </Radio.Group>
            )}
          </div>

          {/* Right: Account Selection */}
          <div className="accountSection">
            <div className="accountSectionHeader">
              <span className="accountTitle">Accounts (All selected automatically)</span>
            </div>
            <div className="accountTableShell">
              <Table
                bordered
                tableLayout="fixed"
                rowSelection={{
                  type: 'checkbox',
                  selectedRowKeys: selectedAccountIds,
                  onChange: handleAccountSelectionChange,
                  columnWidth: 48,
                  getCheckboxProps: () => ({
                    disabled: true,
                  }),
                }}
                columns={[
                  {
                    title: 'Account Name',
                    dataIndex: 'accountName',
                    key: 'accountName',
                    width: 200,
                    ellipsis: true,
                  },
                  {
                    title: 'Role',
                    dataIndex: 'roleId',
                    key: 'roleId',
                    width: 120,
                    ellipsis: true,
                  },
                  {
                    title: 'Description',
                    dataIndex: 'description',
                    key: 'description',
                    width: 320,
                    ellipsis: true,
                  },
                  {
                    title: 'Is Default Account',
                    dataIndex: 'isDefault',
                    key: 'isDefault',
                    width: 150,
                    align: 'center',
                    render: (isDefault: boolean) =>
                      isDefault ? <span className="defaultTag">Yes</span> : null,
                  },
                ]}
                dataSource={accounts}
                loading={isAccountLoading}
                rowKey="id"
                pagination={false}
                locale={{
                  emptyText: 'No accounts available for this environment',
                }}
                className="accountTable"
              />
            </div>
          </div>
        </div>
      </div>

      <div className="modalFooter">
        <Button type="primary" onClick={handleConfirm} className='confirmBtn'>
          Confirm
        </Button>
      </div>
    </Modal>
  );
};

export default EnvAccountModal;