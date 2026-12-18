import React, { useEffect, useState, useRef } from 'react';
import { Card, message } from 'antd';
import { PlayCircleOutlined, CloudDownloadOutlined } from '@ant-design/icons';
import { Button } from 'antd';
import './ExecuteTestCasesStep.less';
import ThemeTest from './commons/ExecuteLeft/ExecuteLeft';
import TableInfo from './commons/ExecuteTable/ExecuteTable';
import TopHeader from './commons/ExecuteHeader/ExecuteHeader';
import {
  GetSuiteExecutionStatus,
  GetLockedTestCasesByBatchRunId,
  getBatchRunList,
  BatchDownloadLockedTestCaseScripts,
  createTestCaseRunBatch
} from '@/api/projectApi';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';

// 直接在文件顶部定义需要的类型
interface HeaderStats {
  Id: string;
  TotalCaseCount: number;        // 总数
  SuccessCaseCount: number;       // 成功数
  FailedCaseCount: number;        // 失败数
  RequestResolutionCount: number; // 待处理数
  SuccessRate: number;            // 成功率
  Description: string;
  RunTime: string;
  BaseModifyTime: string;
}

// 定义左侧组件需要的项目接口
interface ProjectItem {
  id: string;
  title: string;
  userName: string;
  passCount: number;
  failCount: number;
  totalCount: number;
  testPhase?: string;
  role?: string;
}

// 定义后台返回的数据结构
interface BackendSuiteData {
  Module: string;
  Tester: string;
  Pass: number;
  Fail: number;
  PassRate: string;
  Completed: string;
}

// 定义表格数据类型 - 简化版本
interface TableTestCaseItem {
  Id?: string;
  TestId?: string;
  TestName?: string;
  Summary?: string;
  Status?: string;
  RunResult?: string;
  Runtime?: string;
  AutomationManual?: string;
  MapType?: number;
  BrckingChangeId?: string | null;
}

// 转换函数
const transformBackendDataToProjects = (backendData: BackendSuiteData[]): ProjectItem[] => {
  if (!backendData || !Array.isArray(backendData)) {
    return [];
  }
  return backendData.map((item, index) => ({
    id: `${index + 1}`,
    title: item.Module || 'Unknown Suite',
    userName: item.Tester || 'System',
    passCount: item.Pass || 0,
    failCount: item.Fail || 0,
    totalCount: (item.Pass || 0) + (item.Fail || 0),
    testPhase: 'Testing',
    role: 'Tester'
  }));
};

interface ExecuteTestCasesStepProps {
  batchRunId: string;
  onAddMoreSuites?: () => void;
}

const ExecuteTestCasesStep: React.FC<ExecuteTestCasesStepProps> = ({ batchRunId, onAddMoreSuites }) => {
  const [leftSideData, setLeftSideData] = useState<ProjectItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [tableLoading, setTableLoading] = useState<boolean>(false);
  const [selectedSuite, setSelectedSuite] = useState<ProjectItem | null>(null);
  const [tableData, setTableData] = useState<TableTestCaseItem[]>([]);
  const [tableTotal, setTableTotal] = useState<number>(0);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(10);
  const [headerStats, setHeaderStats] = useState<HeaderStats | undefined>(undefined);
  const [filterStatus, setFilterStatus] = useState<string | null>(null); // 'pass', 'fail', 'pending' 或 null（全部）

  const hasProcessedReportFilter = useRef(false);
  // const [environmentId, setEnvironmentId] = useState<string>('');


  // 新增：从 sessionStorage 获取报表传来的筛选状态
  useEffect(() => {
    // 检查是否有来自报表的筛选状态
    const reportFilterStatus = sessionStorage.getItem('reportFilterStatus');
    if (reportFilterStatus) {
      setFilterStatus(reportFilterStatus);
      // 清除 sessionStorage 中的筛选状态，避免重复使用
      sessionStorage.removeItem('reportFilterStatus');

      // 延迟一点执行筛选，确保表格数据已加载
      setTimeout(() => {
        fetchTableData(reportFilterStatus);
      }, 1000);
    }
  }, []);

  // 获取表格数据 - 只使用batchRunId参数
  const fetchLeftSideData = async () => {
    const envId = sessionStorage.getItem('selectedEnvironmentId');
    console.log('selectedEnvironmentId:', envId, batchRunId);

    if (!envId) {
      message.warning('未找到环境ID，请先选择环境');
      return;
    }

    if (!batchRunId) {
      message.warning('未找到批次运行ID');
      return;
    }

    setLoading(true);
    try {
      const params = {
        pageSize: 10,
        pageIndex: 1,
        batchRunId: batchRunId,
        environmentId: envId
      };

      const response = await GetSuiteExecutionStatus(params);
      console.log('GetSuiteExecutionStatus response:', response);
      const responseData = (response as any).data;
      console.log('GetSuiteExecutionStatus response:1', responseData);

      if (responseData.Tag === 1) {
        const projects = transformBackendDataToProjects(responseData.Data);
        setLeftSideData(projects);

        if (projects.length > 0) {
          setSelectedSuite(projects[0]);

          // 左侧数据加载完成后，检查是否有来自报表的筛选
          const reportFilterStatus = sessionStorage.getItem('reportFilterStatus');
          if (reportFilterStatus && !hasProcessedReportFilter.current) {
            setFilterStatus(reportFilterStatus);
            sessionStorage.removeItem('reportFilterStatus');
            hasProcessedReportFilter.current = true;
            // 使用筛选状态获取表格数据
            await fetchTableData(reportFilterStatus);
          } else {
            // 没有筛选，获取全部表格数据
            await fetchTableData();
          }

          await fetchHeaderStats(projects[0]);
        }
      } else {
        message.error(responseData.Message || '数据加载失败');
      }
    } catch (error) {
      console.error('获取左侧数据失败:', error);
      message.error('获取左侧数据失败');
    } finally {
      setLoading(false);
    }
  };



  // 处理顶部统计区域的筛选点击
  const handleStatFilterClick = async (type: 'pass' | 'fail' | 'pending') => {
    setFilterStatus(type);
    // 只使用batchRunId进行筛选
    await fetchTableData(type);
  };

  useEffect(() => {
    // 检查是否有来自报表的筛选状态（从路由state）
    const checkForReportFilter = async () => {
      // 这里假设你是通过路由state传递的，如果是通过sessionStorage，则上面的逻辑已经处理
      // 如果是从路由state传递，你需要通过useLocation获取
      // 由于你没有在组件中使用useLocation，我假设你仍然使用sessionStorage

      // 但为了确保数据加载后应用筛选，我们在leftSideData加载后处理
      if (leftSideData.length > 0 && selectedSuite && !hasProcessedReportFilter.current) {
        const reportFilterStatus = sessionStorage.getItem('reportFilterStatus');
        if (reportFilterStatus) {
          setFilterStatus(reportFilterStatus);
          sessionStorage.removeItem('reportFilterStatus');
          hasProcessedReportFilter.current = true;
          await fetchTableData(reportFilterStatus);
        }
      }
    };

    checkForReportFilter();
  }, [leftSideData, selectedSuite]); // 当leftSideData或selectedSuite变化时检查

  // 获取头部统计信息
  const fetchHeaderStats = async (_suite: ProjectItem) => {
    const projectString = localStorage.getItem('selectedProject');
    const selectedProject = projectString ? JSON.parse(projectString) : null;
    const envId = sessionStorage.getItem('selectedEnvironmentId');

    if (!envId || !batchRunId) return;

    try {
      const params = {
        projectId: selectedProject,
        environmentId: envId,
        batchRunId: batchRunId,
        runStatus: 3
      };

      const response = await getBatchRunList(params);
      const responseData = (response as any).data;

      if (responseData.Tag === 1 && Array.isArray(responseData.Data) && responseData.Data.length > 0) {
        const firstItem = responseData.Data[0];

        // 根据后台返回的字段结构调整
        const stats: HeaderStats = {
          Id: String(firstItem.BatchRunId || ''),
          TotalCaseCount: firstItem.TotalCaseCount || 0,
          SuccessCaseCount: firstItem.SuccessCaseCount || 0,
          FailedCaseCount: firstItem.FailedCaseCount || 0,
          RequestResolutionCount: firstItem.RequestResolutionCount || 0,
          SuccessRate: firstItem.SuccessRate || 0,
          Description: firstItem.Description || '',
          RunTime: firstItem.CreateTime || '',
          BaseModifyTime: firstItem.CreateTime || '',
        };

        setHeaderStats(stats);
      } else {
        setHeaderStats(undefined);
      }
    } catch (error) {
      console.error('Failed to fetch header stats:', error);
      setHeaderStats(undefined);
    }
  };



  // 处理左侧导航点击
  const handleLeftNavClick = async (item: ProjectItem) => {
    console.log('点击的套件:', item);
    setSelectedSuite(item);
    setCurrentPage(1);
    setFilterStatus(null); // 切换套件时清除筛选
    hasProcessedReportFilter.current = false; // 重置报表筛选标记
    // 只使用batchRunId获取表格数据
    await fetchTableData();
    await fetchHeaderStats(item);
  };

  // 处理表格分页变化
  const handleTablePageChange = async (page: number, size?: number) => {
    setCurrentPage(page);
    if (size) setPageSize(size);
    // 只使用batchRunId获取表格数据
    await fetchTableData();
  };

  // 处理下载脚本
  const handleDownloadAllScripts = async () => {
    try {
      const projectString = localStorage.getItem('selectedProject');
      const selectedProject = projectString ? JSON.parse(projectString) : null;
      const envId = sessionStorage.getItem('selectedEnvironmentId');

      if (!selectedSuite?.title || !envId || !selectedProject) {
        message.warning('缺少必要参数，请确保已选择套件、环境和项目');
        return;
      }

      const params = {
        module: selectedSuite.title,
        environmentId: envId,
        projectId: selectedProject,
      };

      const response = await BatchDownloadLockedTestCaseScripts(params);
      const responseData = response.data;

      if (responseData?.Tag !== 1) {
        message.error(responseData?.Message || '打包脚本失败');
        return;
      }

      const filePath = responseData.Data;
      if (!filePath) {
        message.error('未返回文件路径');
        return;
      }

      const fileName = filePath.replace(/\\/g, '/').split('/').pop() || 'scripts.zip';
      const normalizedPath = filePath.replace(/\\/g, '/').replace(/^\/+/, '');
      const baseUrl = import.meta.env.VITE_API_BASE_URL;
      const downloadUrl = `${baseUrl}/${normalizedPath}`;

      const link = document.createElement('a');
      link.href = downloadUrl;
      link.download = fileName;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);

      message.success(`开始下载：${fileName}`);
    } catch (error) {
      console.error('下载失败:', error);
      message.error('下载失败');
    }
  };

  // 处理批量运行
  const handleBatchRunAll = async () => {
    try {
      const projectString = localStorage.getItem('selectedProject');
      const selectedProject = projectString ? JSON.parse(projectString) : null;
      const envId = sessionStorage.getItem('selectedEnvironmentId');

      if (!envId || !selectedProject) {
        message.warning('缺少必要参数，请确保已选择环境和项目');
        return;
      }

      // 判断是否有数据
      if (leftSideData.length === 0) {
        message.warning('没有可运行的套件');
        return;
      }

      // 获取所有模块的名称，用逗号连接
      const modulesParam = leftSideData.map(item => item.title).join(',');

      console.log('所有模块:', leftSideData);
      console.log('批量运行模块参数:', modulesParam);

      const params = {
        modules: modulesParam,
        environmentId: envId,
      };

      const response = await createTestCaseRunBatch(params);
      const responseData = response.data;

      if (responseData?.Tag !== 1) {
        message.error(responseData?.Message || '运行失败');
        return;
      }

      message.success(responseData?.Message || '操作成功');

      // 可选：运行成功后刷新表格数据
      await fetchTableData();

    } catch (error) {
      console.error('运行失败:', error);
      message.error('运行失败');
    }
  };

  // 获取表格数据 - 只使用batchRunId参数
  const fetchTableData = async (statusFilter?: string | null) => {
    console.log('fetchTableData called with statusFilter:', statusFilter);

    const envId = sessionStorage.getItem('selectedEnvironmentId');

    if (!envId || !batchRunId) {
      return;
    }

    setTableLoading(true);
    try {
      // 如果传了 statusFilter，就用传入的；否则用组件状态 filterStatus
      const finalFilter = statusFilter !== undefined ? statusFilter : filterStatus;

      let statusParam = 0; // 默认：全部
      if (finalFilter === 'pass') {
        statusParam = 1;
      } else if (finalFilter === 'fail') {
        statusParam = 2;
      } else if (finalFilter === 'pending') {
        statusParam = 3;
      }

      // 只使用batchRunId和必要的筛选参数
      const params = {
        batchRunId: batchRunId,
        environmentId: envId,
        status: statusParam,
      };

      console.log('Fetching with params:', params); // 添加日志

      const response = await GetLockedTestCasesByBatchRunId(params);
      const responseData = (response as any).data;
      console.log('GetLockedTestCasesByBatchRunId response:', responseData);

      if (responseData.Tag === 1) {
        // 处理数据，无论是否有数据都正常显示
        const dataArray = responseData.Data || [];
        const transformedData = dataArray.map((item: any) => ({
          Id: item.TestCaseId?.toString(),
          TestId: item.TestId,
          TestName: item.TestName,
          Summary: item.TestName,
          Status: item.RunStatus?.toString(),
          RunResult: item.RunResult?.toString(),
          Runtime: item.RunTime,
          AutomationManual: item.IsAutomation === 1 ? 'Automation' : 'Manual',
          MapType: item.IsAutomation,
          BrckingChangeId: item.Requestresolution
        }));

        setTableData(transformedData);
        setTableTotal(responseData.Total || transformedData.length);
      } else {
        setTableData([]);
        setTableTotal(0);
        if (responseData.Message) {
          message.info(responseData.Message);
        }
      }
    } catch (error) {
      console.error('获取表格数据失败:', error);
      message.error('获取表格数据失败');
    } finally {
      setTableLoading(false);
    }
  };


  // 处理创建新套件
  const handleCreateNewSuite = () => {
    if (onAddMoreSuites) {
      onAddMoreSuites();
    } else {
      message.info('准备添加更多套件');
    }
  };

  // 组件加载时获取数据
  useEffect(() => {
    if (batchRunId) {
      fetchLeftSideData();
    } else {
      setLeftSideData([]);
      setSelectedSuite(null);
      setTableData([]);
    }
  }, [batchRunId]);

  return (
    <div className="container">
      <div className="step-header">
        <div className='header-title'>
          <h2>Configuration</h2>
        </div>
        <div className='header-button'>
          <Button
            icon={<CloudDownloadOutlined />}
            className='btn-out'
            onClick={handleDownloadAllScripts}
          >
            Download All Scripts
          </Button>
          <Button
            icon={<PlayCircleOutlined />}
            type="primary"
            shape="round"
            className={`btn-view ${PRIMARY_CTA_GRADIENT_CLASS}`}
            style={primaryCtaButtonStyle}
            onClick={handleBatchRunAll}
          >
            Batch Run All Test Case
          </Button>
        </div>
      </div>

      <Card className="step-card">
        <TopHeader
          statsInfo={headerStats}
          suiteName={selectedSuite?.title}
          onClickStat={handleStatFilterClick}
          onConfirm={() => {
            if (selectedSuite) fetchHeaderStats(selectedSuite);
          }}
        />
        <div className="step-content">
          <div className="step-content-left">
            <ThemeTest
              projects={leftSideData}
              loading={loading}
              onNavClick={handleLeftNavClick}
              onOpenCreateModal={handleCreateNewSuite}
            />
          </div>
          <div className="step-content-right">
            <TableInfo
              dataSource={tableData}
              loading={tableLoading}
              total={tableTotal}
              currentPage={currentPage}
              pageSize={pageSize}
              onPageChange={handleTablePageChange}
              selectedSuite={selectedSuite}
            />
          </div>
        </div>
      </Card>
    </div>
  );
};

export default ExecuteTestCasesStep;