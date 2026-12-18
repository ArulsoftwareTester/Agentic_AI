import React, { useState, useEffect } from 'react';
import { Flex } from 'antd';
import styles from './index.module.less';

// API & Query Hook
import { useQuery, useQueryClient } from 'react-query';
import { GetListJsonEnvironment, GetPageListJsonAgentAccountSecret } from '@/api/projectApi';

// Components
import EnvironmentPanel from './components/EnvironmentPanel';
import AccountTable from './components/AccountTable';
import SearchPanel from './components/SearchPanel';

// Types
interface Environment {
  id: string;
  token?: string;
  baseCreateTime?: string;
  baseCreatorId?: number;
  baseVersion?: number;
  baseModifyTime?: string;
  baseModifierId?: number;
  baseIsDelete?: number;
  environmentName: string;
  isDefault: boolean;
  targetServerURL: string;
  homePageURL: string;
  description: string;
}

interface Account {
  id: string;
  token: string;
  baseCreateTime: string;
  baseCreatorId: number;
  baseVersion: number;
  baseModifyTime: string;
  baseModifierId: number;
  baseIsDelete: number;
  accountName: string;
  isDefault: boolean;
  environmentId: string;
  roleId: string;
  description: string;
  secret: string;
  extensionSecret: string;
  homePageURL: string;
}

const Account: React.FC = () => {
  const [selectedEnvironmentId, setSelectedEnvironmentId] = useState<string | null>(null);
  const [selectedEnvironment, setSelectedEnvironment] = useState<Environment | null>(null);

  // 搜索条件状态
  const [searchConditions, setSearchConditions] = useState({
    accountName: '',
    roleId: '',
    isDefault: '', // 'All' | 'true' | 'false'
    pageSize: 20,
    pageIndex: 1
  });

  // 分页状态
  const [current, setCurrent] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [environmentSearchValue, setEnvironmentSearchValue] = useState('');

  const queryClient = useQueryClient();

  // 获取 projectId
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 获取左侧环境列表数据 - 使用假数据
  const { data: envData, isLoading: isEnvLoading, refetch: refetchEnvironments } = useQuery(
    ['environmentList', environmentSearchValue],
    async () => {
      const params: any = {
        projectId: getSelectedProject()
      };
      
      if (environmentSearchValue) {
        params.environmentName = environmentSearchValue;
      }
      
      const response = await GetListJsonEnvironment(params);
      console.log('GetListJsonEnvironment 返回数据:', response);
      return response.data;
    }
  );

  // 将接口返回的数据映射为 Environment 类型数组
  const environments: Environment[] = Array.isArray(envData?.Data)
    ? envData.Data.map((item: any) => ({
      id: item.Id,
      token: item.Token || '',
      baseCreateTime: item.BaseCreateTime || '',
      baseCreatorId: item.BaseCreatorId || 0,
      baseVersion: item.BaseVersion || 0,
      baseModifyTime: item.BaseModifyTime || '',
      baseModifierId: item.BaseModifierId || 0,
      baseIsDelete: item.BaseIsDelete || 0,
      environmentName: item.EnvironmentName || '',
      isDefault: item.IsDefault || false,
      targetServerURL: item.TargetServerURL || '',
      description: item.Description || '',
      homePageURL: item.HomePageURL || '' // 修正：从 HomePageUrl 改为 HomePageURL
    }))
    : [];


  // 获取右侧账号表格数据 - 使用假数据
  const {
    data: accountData,
    isLoading: isAccountLoading,
    refetch: refetchAccounts,
    isFetching,
  } = useQuery(
    ['accountList', selectedEnvironmentId, searchConditions],
    async () => {
      if (!selectedEnvironmentId) return { data: [], total: 0 };

       const apiParams: any = {
         pageSize: searchConditions.pageSize,
         pageIndex: searchConditions.pageIndex,
         environmentId: selectedEnvironmentId,
         isDefault: searchConditions.isDefault === '' ? null : searchConditions.isDefault === 'true'
       };
       
       // 只有在有值时才传递 accountName 和 roleId
       if (searchConditions.accountName) {
         apiParams.accountName = searchConditions.accountName;
       }
       
       if (searchConditions.roleId) {
         apiParams.roleId = searchConditions.roleId;
       }
      const res = await GetPageListJsonAgentAccountSecret(apiParams);
      console.log('GetPageListJsonAgentAccountSecret 返回数据:', res.data?.Data);
      return { data: res.data?.Data || [], total: res.data?.Total || 0 };

    },
    {
      enabled: !!selectedEnvironmentId,
      refetchOnWindowFocus: false,
    }
  );

  const accounts: Account[] = Array.isArray(accountData?.data)
    ? accountData.data.map((item: any) => ({
      id: item.Id,
      token: item.Token || '',
      baseCreateTime: item.BaseCreateTime || '',
      baseCreatorId: item.BaseCreatorId || 0,
      baseVersion: item.BaseVersion || 0,
      baseModifyTime: item.BaseModifyTime || '',
      baseModifierId: item.BaseModifierId || 0,
      baseIsDelete: item.BaseIsDelete || 0,
      accountName: item.AccountName || '',
      isDefault: item.IsDefault || false,
      environmentId: item.EnvironmentId || '',
      roleId: item.RoleId || '',
      description: item.Description || '',
      secret: item.Secret || '',
      homePageURL: item.HomePageURL || '',
      extensionSecret: item.ExtensionSecret || ''
    }))
    : [];

  console.log('映射后的 accounts 数据:', accounts);

  // 处理点击环境的事件
  const handleEnvironmentClick = (item: Environment) => {
    setCurrent(1);
    setPageSize(20);
    setSearchConditions(prev => ({
      ...prev,
      pageIndex: 1,
      pageSize: 20
    }));

    setSelectedEnvironmentId(item.id);
    setSelectedEnvironment(item);
    refetchAccounts();
  };

  // 自动选择第一个环境
  useEffect(() => {
    if (environments.length > 0 && !selectedEnvironmentId) {
      const firstEnv = environments[0];
      setSelectedEnvironmentId(firstEnv.id);
      setSelectedEnvironment(firstEnv);
    }
  }, [environments]);

  const handlePageChange = (page: number, pageSize?: number) => {
    setCurrent(page);
    if (pageSize) {
      setPageSize(pageSize);
      setSearchConditions(prev => ({
        ...prev,
        pageSize: pageSize,
        pageIndex: page
      }));
    }
  };

  const refreshData = () => {
    setCurrent(1);
    queryClient.invalidateQueries(['accountList', selectedEnvironmentId, searchConditions]);
  };

  // 处理搜索表单提交
  const handleSearch = (values: any) => {
    console.log('搜索参数:', values);
    setSearchConditions({
      ...searchConditions,
      accountName: values.accountName || '',
      roleId: values.roleId || '',
      isDefault: values.isDefault || '',
      pageIndex: 1,
      pageSize: searchConditions.pageSize
    });

    setCurrent(1);
    refetchAccounts();
  };

  // 处理搜索表单重置
  const handleReset = () => {
    console.log('重置搜索条件');
    setSearchConditions({
      accountName: '',
      roleId: '',
      isDefault: '',
      pageSize: 20,
      pageIndex: 1
    });
    setCurrent(1);
    setPageSize(20);
    refetchAccounts();
  };

  return (
    <div className={styles['account-page']}>
      <Flex className={styles['account-container']}>
        <div className={styles.leftPanel}>
          <EnvironmentPanel
            environments={environments}
            loading={isEnvLoading}
            onEnvironmentClick={handleEnvironmentClick}
            selectedId={selectedEnvironmentId}
            onEnvironmentAdded={refetchEnvironments}
            onSearchChange={setEnvironmentSearchValue}
            searchValue={environmentSearchValue}
          />
        </div>
        <div className={styles.rightPanel}>
          {/* 搜索面板 */}
          <SearchPanel
            onSearch={handleSearch}
            onReset={handleReset}
          />

          {/* 主表格区域 */}
          <div className={styles.main}>
            <AccountTable
              data={accounts}
              loading={isAccountLoading || isFetching}
              total={accountData?.total || 0}
              pageSize={pageSize}
              current={current}
              onChangePage={handlePageChange}
              refresh={refreshData}
              selectedEnvironment={selectedEnvironment}
            />
          </div>
        </div>
      </Flex>
    </div>
  );
};

export default Account;