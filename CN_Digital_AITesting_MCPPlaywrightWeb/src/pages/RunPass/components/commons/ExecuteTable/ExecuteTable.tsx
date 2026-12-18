import React, { useState, useEffect } from 'react';
import { Alert, Table, Button, Empty, Modal, Form, Input, message } from 'antd';
import { CommonButton } from '../../../../../components/CommonButton/CommonButton';
import { InfoCircleOutlined, ToolOutlined } from '@ant-design/icons';
import './ExecuteTable.less';
import { createStyles } from 'antd-style';
import { CustomPagination } from '../../../../../components/CustomPagination/CustomPagination';
import { UpdateTestCaseRequestResolution } from '@/api/projectApi';

const useStyle = createStyles(({ prefixCls, css }) => ({
  customTable: css`
    && {
      .${prefixCls}-table-container {
        padding-bottom: 10px;
        .${prefixCls}-table-body, .${prefixCls}-table-content {
          scrollbar-width: thin;
          scrollbar-color: #eaeaea transparent;
          scrollbar-gutter: stable;
        }
      }
    }
  `,
  fixedRowHeight: css`
    .ant-table-tbody > tr > td {
      height: 40px;
      padding: 8px 16px;
    }
  `,
}));

// 定义 TestCase 接口
interface TestCase {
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

interface ExecuteTableProps {
  dataSource?: TestCase[];  // 修改为 dataSource 以匹配 Ant Design Table 的命名
  loading?: boolean;  // 加载状态
  total?: number;     // 总数据条数
  currentPage?: number; // 当前页码
  pageSize?: number;   // 每页条数
  onPageChange?: (page: number, pageSize?: number) => void; // 分页变化回调
  selectedSuite?: any; // 选中的套件信息
  onRequestResolutionSuccess?: () => void; // 请求解决方案成功后的回调
}

const ExecuteTable: React.FC<ExecuteTableProps> = ({
  dataSource = [],  // 修改为 dataSource
  loading = false,
  total = 0,
  currentPage = 1,
  pageSize = 10,
  onPageChange,
  onRequestResolutionSuccess,
}) => {
  const { styles } = useStyle();
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [isModalVisible, setIsModalVisible] = useState(false);
  const [currentRecord, setCurrentRecord] = useState<TestCase | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm();

  // 当数据变化时，清空选中行
  useEffect(() => {
    setSelectedRowKeys([]);
  }, [dataSource]);  // 修改为 dataSource

  const handleAddToSuite = (record: TestCase) => {
    setCurrentRecord(record);
    setIsModalVisible(true);
  };

  const handleModalCancel = () => {
    setIsModalVisible(false);
    setCurrentRecord(null);
    form.resetFields();
  };

  const handleModalSubmit = async () => {
    try {
      const values = await form.validateFields();

      if (!currentRecord?.Id) {
        message.error('TestCase ID is missing');
        return;
      }

      setSubmitting(true);

      // 调用更新接口
      const response = await UpdateTestCaseRequestResolution({
        caseId: currentRecord.Id,
        requestresolution: values.description
      });

      // 处理响应
      if (response && response.data.Tag === 1) {
        message.success('Request resolution submitted successfully');

        // 调用成功回调
        if (onRequestResolutionSuccess) {
          onRequestResolutionSuccess();
        }

        // 关闭弹窗
        handleModalCancel();
      } else {
        message.error(response?.data.Message || 'Failed to submit request resolution');
      }
    } catch (error: any) {
      console.log('Validation failed:', error);

      // 处理 API 调用错误
      if (error.response) {
        message.error(error.response?.data.Message || 'Failed to submit request');
      } else if (error.request) {
        message.error('Network error, please try again');
      } else {
        message.error(error.message || 'Failed to submit request');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const rowSelection = {
    selectedRowKeys,
    onChange: (newSelectedRowKeys: React.Key[]) => {
      setSelectedRowKeys(newSelectedRowKeys);
    },
  };

  const columns = [
    {
      title: 'Test Case ID',
      dataIndex: 'TestId',
      key: 'TestId',
      width: 120,
      fixed: 'left' as const,
    },
    {
      title: 'Summary',
      dataIndex: 'Summary',
      key: 'Summary',
      width: 200,
      render: (text: string) => text || '-',
    },
    {
      title: 'Test Case Name',
      dataIndex: 'TestName',
      key: 'TestName',
      width: 180,
      render: (text: string) => text || '-',
    },
    {
      title: 'Status',
      dataIndex: 'Status',
      key: 'Status',
      width: 130,
      render: (status: string | number | undefined) => {
        // 安全处理 null/undefined
        if (status == null) {
          return <span>-</span>;
        }

        const numericStatus = typeof status === 'string'
          ? parseInt(status, 10)
          : status; // 如果已经是 number，直接用

        if (numericStatus === 0) {
          return (
            <div className="statusName">
              <div className="line"></div>
              <div className="font">No Run</div>
            </div>
          );
        } else if (numericStatus === 1) {
          return (
            <div className="statusName">
              <div className="line startbg"></div>
              <div className="font start">No Start</div>
            </div>
          );
        } else if (numericStatus === 2) {
          return (
            <div className="statusName">
              <div className="line runningbg"></div>
              <div className="font running">Running</div>
            </div>
          );
        } else if (numericStatus === 3) {
          return (
            <div className="statusName">
              <div className="line finishbg"></div>
              <div className="font finish">Finished</div>
            </div>
          );
        }

        // 兜底：未知状态
        return <span>Invalid: {status}</span>;
      }
    },
    {
      title: 'Run result',
      dataIndex: 'RunResult',
      key: 'RunResult',
      width: 120,
      render: (status: string) => {
        const handleClick = () => {
          // getBatchDetail(record.Id);
        };
        const statusNum = parseInt(status, 10);
        if (statusNum === 0) {
          return (
            <span className="pending" onClick={handleClick}>
              {' '}
              Pending
            </span>
          );
        } else if (statusNum === 1) {
          return (
            <span className="pass" onClick={handleClick}>
              Pass
            </span>
          );
        } else if (statusNum === 2) {
          return (
            <span className="fail" onClick={handleClick}>
              Fail
            </span>
          );
        }
      },
    },
    {
      title: 'Runtime',
      dataIndex: 'Runtime',
      key: 'Runtime',
      width: 100,
      render: (time: string) => time || '-',
    },
    {
      title: 'Automation/Manual',
      dataIndex: 'AutomationManual',
      key: 'AutomationManual',
      width: 150,
      render: (type: string) => (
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
      ),
    },
    {
      title: 'Operation',
      key: 'operation',
      fixed: 'right' as const,
      width: 180,
      render: (_: any, record: TestCase) => {
        return (
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <Button
              type="link"
              size="small"
              style={{ padding: 0, color: '#006BD3' }}
              onClick={() => handleAddToSuite(record)}
            >
              <ToolOutlined />Request resolution
            </Button>
          </div>
        );
      },
    },
  ];

  // 处理分页变化
  const handlePageChange = (page: number, size?: number) => {
    if (onPageChange) {
      onPageChange(page, size);
    }
  };


  return (
    <div className="execute-table-container">
      <Alert
        message={
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <InfoCircleOutlined style={{ color: '#F29202', fontSize: '16px' }} />
            <span style={{ fontSize: '14px' }}>
              <strong style={{ color: '#F29202' }}>Notice:</strong> Manual cases will not be executed, but they will be counted in the pass rate.
            </span>
          </div>
        }
        type="info"
        showIcon={false}
        style={{
          backgroundColor: '#FFF0DA',
          border: 'none',
          borderRadius: '8px',
          padding: '12px 16px',
          marginBottom: '16px',
        }}
      />

      <div className="table-container">
        <Table<TestCase>
          className={`${styles.customTable} ${styles.fixedRowHeight}`}
          columns={columns}
          dataSource={dataSource}  // 使用 dataSource
          rowKey={(record) => record.Id || record.TestId || Math.random().toString()}
          pagination={false}
          scroll={{ x: 2000, y: 'calc(120vh - 680px)' }}
          bordered
          rowSelection={rowSelection}
          loading={loading}
          style={{ flex: 1, background: '#fff' }}
          locale={{
            emptyText: (
              <Empty
                style={{ height: 'calc(100vh - 300px)' }}
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="No Data"
              />
            ),
          }}
        />
      </div>

      <CustomPagination
        align="start"
        current={currentPage}
        pageSize={pageSize}
        total={total}
        onChange={handlePageChange}
        showSizeChanger={true}
        showQuickJumper={true}
        showTotal={(total) => `Total ${total} items`}
      />

      {/* Request Resolution Modal */}
      <Modal
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ fontSize: '20px', fontWeight: 'bold' }}>Request resolution</span>
          </div>
        }
        open={isModalVisible}
        onCancel={handleModalCancel}
        footer={[
          <Button
            key="cancel"
            onClick={handleModalCancel}
            style={{ borderRadius: '13px' }}
            disabled={submitting}
          >
            Cancel
          </Button>,
          <CommonButton
            key="submit"
            onClick={handleModalSubmit}
            loading={submitting}
            disabled={submitting}
            style={{
              padding: '0 24px',
              height: '32px'
            }}
          >
            Submit
          </CommonButton>,
        ]}
        width={600}
        destroyOnHidden
      >
        <Form
          form={form}
          layout="vertical"
          style={{ marginTop: '20px' }}
        >
          {/* 显示当前选中的测试用例信息 */}

          <Form.Item
            label={
              <span style={{ fontSize: '14px', fontWeight: 'bold' }}>
                Description <span style={{ color: '#ff4d4f' }}>*</span>
              </span>
            }
            name="description"
            rules={[
              { required: true, message: 'Please enter description' },
              { max: 500, message: 'Description cannot exceed 500 characters' }
            ]}
          >
            <Input.TextArea
              rows={6}
              placeholder="Please describe the problem"
              showCount
              maxLength={500}
              disabled={submitting}
            />
          </Form.Item>

          {/* 这里可以根据需要添加更多字段 */}
        </Form>
      </Modal>
    </div>
  );
};

export default ExecuteTable;