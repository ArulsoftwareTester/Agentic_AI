import React, { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Table, Button, message } from 'antd';
import { EllipsisOutlined, EnterOutlined, FileExcelOutlined } from '@ant-design/icons';
import type { ColumnsType, TableRowSelection } from 'antd/es/table/interface';
import { useQuery } from 'react-query';
import dayjs from 'dayjs';
import { CustomPagination } from '@/components/CustomPagination/CustomPagination';
import {
  GetProblemTestCasesByCategory
} from '@/api/projectApi';
import './index.less';

// 根据后端返回的数据结构调整接口
interface ProblemTestCaseItem {
  TestCaseId: string;
  Category: string;
  IssueSummary: string | null;
  TestCaseName: string;
  Status: string;
  RunResult: string;
  Role: string | null;
  Runtime: string;
  AutomationManual: string;
  RequestResolution: string | null;
}

// 后端返回的完整数据结构
interface ApiResponse {
  Total: number;
  Data: ProblemTestCaseItem[];
  Tag: number;
  Message: string;
  Description: string | null;
}

interface SearchConditions {
  batchRunId: string;
  problemCategory: string;
  environmentId: string;
  pageSize: number;
  pageIndex: number;
}

// 状态配置
const STATUS_CONFIG: Record<string, { text: string; color: string; badgeColor: string }> = {
  'in progress': {
    text: 'In Progress',
    color: '#1890ff',
    badgeColor: '#1890ff'
  },
  'pending': {
    text: 'Pending',
    color: '#faad14',
    badgeColor: '#faad14'
  },
  'running': {
    text: 'Running',
    color: '#1890ff',
    badgeColor: '#1890ff'
  },
  'completed': {
    text: 'Completed',
    color: '#52c41a',
    badgeColor: '#52c41a'
  },
  'failed': {
    text: 'Failed',
    color: '#ff4d4f',
    badgeColor: '#ff4d4f'
  }
};

// 请求解决方案配置
const REQUEST_RESOLUTION_CONFIG: Record<string, { text: string; color: string }> = {
  'requested': {
    text: 'Requested',
    color: '#1890ff'
  },
  'in progress': {
    text: 'In Progress',
    color: '#faad14'
  },
  'resolved': {
    text: 'Resolved',
    color: '#52c41a'
  },
  'rejected': {
    text: 'Rejected',
    color: '#ff4d4f'
  }
};

// 固定的列定义，确保表头始终显示
const columns: ColumnsType<ProblemTestCaseItem> = [
  {
    title: 'Test Case ID',
    dataIndex: 'TestCaseId',
    key: 'TestCaseId',
    width: 120,
    render: (text: string) => text || '-',
  },
  {
    title: 'Test Case Name',
    dataIndex: 'TestCaseName',
    key: 'TestCaseName',
    width: 250,
    render: (text: string, record: ProblemTestCaseItem) => (
      <div style={{ position: 'relative' }}>
        <span>{text || '-'}</span>
        {record?.IssueSummary && (
          <Button
            type="link"
            className='moreBtn'
            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
          />
        )}
      </div>
    ),
  },
  {
    title: 'Category',
    dataIndex: 'Category',
    key: 'Category',
    width: 200,
    render: (text: string) => text || '-',
  },
  {
    title: 'Status',
    dataIndex: 'Status',
    key: 'Status',
    width: 120,
    render: (status: string) => {
      const config = STATUS_CONFIG[status?.toLowerCase()] || {
        text: status || '-',
        color: '#8c8c8c',
        badgeColor: '#8c8c8c'
      };
      return (
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <div
            style={{
              width: '8px',
              height: '8px',
              borderRadius: '50%',
              backgroundColor: config.badgeColor,
              flexShrink: 0
            }}
          />
          <span style={{ color: config.color, fontWeight: 500 }}>
            {config.text}
          </span>
        </div>
      );
    },
  },
  {
    title: 'Run result',
    dataIndex: 'RunResult',
    key: 'RunResult',
    width: 120,
    render: (status: string) => {
      if (status === 'Pending') {
        return <span className="pending">Pending</span>;
      } else if (status === 'Pass') {
        return <span className="pass">Pass</span>;
      } else if (status === 'Fail') {
        return <span className="fail">Fail</span>;
      }
      return <span>-</span>;
    },
  },
  {
    title: 'Role',
    dataIndex: 'Role',
    key: 'Role',
    width: 120,
    render: (text: string | null) => text || '-',
  },
  {
    title: 'Runtime',
    dataIndex: 'Runtime',
    key: 'Runtime',
    width: 180,
    render: (time: string) => time ? dayjs(time).format('YYYY-MM-DD HH:mm') : '-',
  },
  {
    title: 'Automation/Manual',
    dataIndex: 'AutomationManual',
    key: 'AutomationManual',
    width: 150,
    render: (type: string) => {
      if (!type) return <span>-</span>;
      return (
        <span
          style={{
            backgroundColor: type === 'Automation' ? '#D8FFE9' : '#FFFBD8',
            padding: '5px',
            color: '#2F3133',
            fontWeight: 500,
          }}
        >
          {type}
        </span>
      );
    },
  },
  {
    title: 'Request Resolution',
    dataIndex: 'RequestResolution',
    key: 'RequestResolution',
    width: 150,
    render: (requestResolution: string | null) => {
      if (!requestResolution) return <span style={{ color: '#8c8c8c' }}>-</span>;
      const config = REQUEST_RESOLUTION_CONFIG[requestResolution?.toLowerCase()] || {
        text: requestResolution,
        color: '#8c8c8c'
      };
      return (
        <span style={{ color: config.color, fontWeight: 500 }}>
          {config.text}
        </span>
      );
    },
  },
];

const ProblemsSummary: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  // 直接从查询参数获取原始字符串值
  const batchRunId = searchParams.get('batchRunId') || '';
  const problemCategory = searchParams.get('problemCategory') || '';
  const environmentId = searchParams.get('environmentId') || '';

  // 搜索条件
  const [searchConditions, setSearchConditions] = useState<SearchConditions>({
    batchRunId,
    problemCategory,
    environmentId,
    pageSize: 50,
    pageIndex: 1,
  });

  // 选中的行
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);

  // 获取列表数据
  const {
    data: response,
    isLoading,
    isError
  } = useQuery<ApiResponse>(
    ['problemTestCases', searchConditions],
    async () => {
      const params = {
        batchId: searchConditions.batchRunId,
        problemCategory: searchConditions.problemCategory,
        environmentId: searchConditions.environmentId,
        pageSize: searchConditions.pageSize,
        pageIndex: searchConditions.pageIndex
      };
      const response = await GetProblemTestCasesByCategory(params);
      return response.data;
    },
    {
      enabled: !!batchRunId && !!problemCategory && !!environmentId,
      retry: false,
    }
  );

  // 表格行选择
  const rowSelection: TableRowSelection<ProblemTestCaseItem> = {
    selectedRowKeys,
    onChange: (selectedKeys: React.Key[]) => {
      setSelectedRowKeys(selectedKeys);
    },
  };

  // 分页变化
  const handlePageChange = (page: number, pageSize: number) => {
    setSearchConditions(prev => ({
      ...prev,
      pageIndex: page,
      pageSize: pageSize,
    }));
  };

  const handleGoBack = () => {
    navigate(-1);
  };

  const handleExportExcel = () => {
    message.info('Export functionality coming soon');
  };

  return (
    <div className="terminology-container">
      {/* 头部 */}
      <div className="page-header-title" onClick={handleGoBack}>
        Run Pass
      </div>

      {/* 操作栏 */}
      <div className="terminology-toolbar">
        <div className='toolbar'>
          <h1
            style={{
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              marginTop: '10px'
            }}
            onClick={handleGoBack}
          >
            <EnterOutlined style={{ fontWeight: 'bold', fontSize: '22px' }} />
            Problems Summary
          </h1>

          <div className="toolbar-right">
            <Button
              shape="round"
              type="default"
              icon={<FileExcelOutlined />}
              style={{ marginRight: 20 }}
              onClick={handleExportExcel}
            >
              Export as Excel
            </Button>
          </div>
        </div>

        {/* 统计信息 */}
        <div className='problems-font'>
          <div className='title'>Total Test Cases</div>
          <div className='count'><span>{response?.Total || 0}</span></div>
          <div className='font'>Issue Summary Count</div>
          <div className='resolution'>
            <span>
              {response?.Data?.filter(item => item?.IssueSummary).length || 0} with issues
            </span>
          </div>
        </div>
      </div>

      {/* 表格区域 - 始终渲染 */}
      <div className="terminology-table">
       
          <Table
            rowSelection={rowSelection}
            columns={columns}
            dataSource={response?.Data || []}
            loading={isLoading}
            rowKey="TestCaseId"
            pagination={false}
            showHeader={true}
            scroll={{ x: 1500, y: 'calc(100vh - 380px)' }}
            locale={{
              emptyText: isError ? (
                <div style={{ padding: '40px', textAlign: 'center', color: '#ff4d4f' }}>
                  Failed to load data
                </div>
              ) : (
                <div style={{ padding: '40px', textAlign: 'center', color: '#999' }}>
                  No Data
                </div>
              ),
            }}
          />
  
      </div>

      {/* 分页 */}
      <div className="terminology-pagination">
        <CustomPagination
          current={searchConditions.pageIndex}
          pageSize={searchConditions.pageSize}
          total={response?.Total || 0}
          onChange={handlePageChange}
        />
      </div>
    </div>
  );
};

export default ProblemsSummary;