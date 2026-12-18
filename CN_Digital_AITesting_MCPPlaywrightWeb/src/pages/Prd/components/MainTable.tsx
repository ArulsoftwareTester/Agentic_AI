import React, { useState, useEffect } from 'react';
import { Table, Button, message, Input, Drawer, Form, Select, Tag } from 'antd';
import { CloseOutlined, EllipsisOutlined, EditOutlined } from '@ant-design/icons';
import BatchActionModal from '../../../components/CommonActionModal/ActionModal';
import { suiteCreate, addTestCaseToSuiteFromLibrary } from '@/api/projectApi';

import { CustomPagination } from '../../../components/CustomPagination/CustomPagination';

// 添加自定义字段配置类型
type BatchFieldConfig = {
  name: string;
  label: string;
  type: 'number' | 'text' | 'select' | 'radio' | 'password' | 'checkbox' | 'import';
  placeholder?: string;
  rules?: any[];
  options?: { value: string; label: string }[];
  customRender?: React.ReactNode;
};

interface TestCase {
  AssociateTestSuite: string;
  LibraryId?: string;
  ProjectId?: string;
  SuiteId?: string;
  FileUploadId?: string;
  TestId?: string | null;
  TestName?: string;
  TestCaseDetail?: string;
  Module?: string;
  Priority?: number;
  Status?: string | null;
  ExpectedResult?: string;
  ActualResult?: string;
  TestPhase?: string;
  BaseVersion?: string | null;
  BaseModifyTime?: string | null;
  BaseModifierId?: string | null;
  BaseCreateTime?: string | null;
  BaseCreatorId?: string | null;
  Id?: string;
  Tag?: string | null;
  Token?: string | null;

  // 前端别名字段
  id?: string;
  name?: string;
  testName?: string;
  moduleName?: string;
  priorityLevel?: number;
  preconditions?: string;
  /** 与后端 / Prd 列表字段一致 */
  Precondition?: string;
  testSteps?: string;
  expectedResults?: string;
  actualResults?: string;
  testDate?: string;
  testId?: string;
}

// select下拉
interface TestSuite {
  id: string;
  name: string;
  description: string;
  caseCount: number;
  lastUpdated: string;
}

interface TestCaseTableProps {
  data: TestCase[];
  loading?: boolean;
  total?: number;
  pageSize?: number;
  current?: number;
  onChangePage?: (page: number, pageSize?: number) => void;
  refresh?: () => void;
  testSuites: TestSuite[];
  selectedTestObj?: TestSuite | null;
  refreshTestSuites: () => void;
  // Drawer控制相关的props
  selectedTestSuiteId: string | null;
  suiteOptions?: { value: string; label: string }[];
  editTestSuite?: TestSuite | null;
  onOpenSettingsDrawer: () => void;
  showWarningIcon?: boolean;
  // 行选择相关属性
  rowSelection?: {
    selectedRowKeys: React.Key[];
    onChange: (selectedRowKeys: React.Key[], selectedRows: TestCase[]) => void;
  };
  isFromUpload?: boolean; // 标识是否来自上传模式
  // 新增：选中行回调
  onRowsSelected?: (selectedRows: TestCase[]) => void;
  // 新增：数据更新回调
  onDataUpdate?: (updatedData: TestCase[]) => void;
}


const TestCaseTable: React.FC<TestCaseTableProps> = ({
  data,
  total,
  pageSize,
  current,
  onChangePage,
  refresh,
  refreshTestSuites,
  suiteOptions = [],
  editTestSuite = null,
  rowSelection, // 接收父组件传递的行选择配置
  isFromUpload = false,
  onRowsSelected, // 选中行回调
  onDataUpdate, // 数据更新回调
}) => {
  const [localData, setLocalData] = useState<TestCase[]>(data); // 本地数据状态
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [selectedRows, setSelectedRows] = useState<TestCase[]>([]); // 新增：存储完整选中行数据
  const [isBatchModalVisible, setIsBatchModalVisible] = useState(false);

  // 同步props.data到localData
  useEffect(() => {
    setLocalData(data);
  }, [data]);
  const [batchFormValues, setBatchFormValues] = useState({
    optionType: 'select',
    libraryId: '',
    newLibraryName: '',
    description: ''
  });
  const [bottomDrawerVisible, setBottomDrawerVisible] = useState(false);
  const [bottomDrawerTitle, setBottomDrawerTitle] = useState('');
  const [bottomDrawerContent, setBottomDrawerContent] = useState('');
  const [isTagNameDrawerVisible, setIsTagNameDrawerVisible] = useState(false);
  const [tagName, setTagName] = useState('');

  // 右侧编辑抽屉相关状态
  const [editDrawerVisible, setEditDrawerVisible] = useState(false);
  const [editingRecord, setEditingRecord] = useState<TestCase | null>(null);
  const [editForm] = Form.useForm();


  // 控制标签抽屉的显示和隐藏
  const toggleTagNameDrawer = (visible: boolean) => {
    setIsTagNameDrawerVisible(visible);
  };

  // 处理标签创建或更新（添加此函数以修复错误）
  const handleCreateOrUpdateTest = () => {
    // 实现标签创建或更新的逻辑
    if (!tagName.trim()) {
      message.warning('请输入标签名称');
      return;
    }

    // 这里可以添加实际的创建/更新逻辑
    message.success(`标签已${isTagNameDrawerVisible ? '更新' : '创建'}: ${tagName}`);
    setTagName('');
    toggleTagNameDrawer(false);
  };

  // 定义内联样式对象
  const styles = {
    bottomDrawer: {
      position: 'fixed' as const,
      bottom: '-50px',
      left: '50%',
      right: '50%',
      zIndex: 19999,
      background: 'white',
      boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)',
      borderRadius: '12px 12px 0 0',
      transition: 'all 0.3s ease-out',
      transform: 'translate(-50%, -50%) scale(0.5)',
      opacity: 0,
      width: '65%',
      minHeight: '350px',
      overflow: 'hidden' as const,
      display: 'flex' as const,
      flexDirection: 'column' as const,
      visibility: 'hidden' as const,
    },

    bottomDrawerOpen: {
      transform: 'translate(-50%, -50%) scale(1)',
      opacity: 1,
      visibility: 'visible' as const
    },
    bottomDrawerHeader: {
      display: 'flex' as const,
      justifyContent: 'space-between' as const,
      alignItems: 'center' as const,
      padding: '16px 24px',
      background: '#f0f2f5',
      borderBottom: '1px solid #e8e8e8',
      fontSize: '22px',
      fontWeight: 600
    },
    bottomDrawerCloseBtn: {
      cursor: 'pointer' as const,
      color: '#999',
      fontSize: '20px',
      transition: 'color 0.2s',
      '&:hover': {
        color: '#333'
      }
    },
    bottomDrawerContent: {
      flex: 1,
      overflow: 'auto' as const,
      padding: '24px',
      background: 'white',
      fontSize: '16px',
      whiteSpace: 'pre-wrap' as const,
      wordWrap: 'break-word' as const,
      lineHeight: 1.8,
      p: { margin: '12px 0' },
      ul: { paddingLeft: '24px', margin: '12px 0' },
      ol: { paddingLeft: '24px', margin: '12px 0' },
      li: { margin: '8px 0' },
      pre: {
        background: '#f5f5f5',
        padding: '12px',
        borderRadius: '4px',
        overflow: 'auto' as const,
        margin: '12px 0'
      },
      code: {
        fontFamily: "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace",
        background: '#f5f5f5',
        padding: '2px 6px',
        borderRadius: '4px',
        fontSize: '14px'
      }
    }
  };

  // 处理文本内容中的换行符
  const formatTextWithLineBreaks = (text: string) => {
    return text.replace(/\n/g, '<br>');
  };

  // 打开详细内容的底部弹框
  const openDetailBottomDrawer = (title: string, content: string) => {
    setBottomDrawerTitle(title);
    setBottomDrawerContent(formatTextWithLineBreaks(content || ''));
    setBottomDrawerVisible(true);
  };


  useEffect(() => {
    if (editTestSuite) {
      console.log('当前编辑的测试套件:', editTestSuite);
    }
  }, [editTestSuite]);


  // 获取本地存储的项目信息
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 批量添加到测试套件
  const handleBatchAddToSuite = async (values: any) => {
    if (selectedIds.length === 0) {
      message.warning('请选择要添加的测试用例');
      return;
    }

    // 优化：使用完整的选中行数据
    if (selectedRows.length === 0) {
      message.warning('未找到完整的选中数据');
      return;
    }

    try {
      let targetSuiteId;

      if (values.optionType === 'select') {
        if (!values.libraryId) {
          message.warning('请选择测试套件');
          return;
        }
        targetSuiteId = values.libraryId;
      } else {
        if (!values.newLibraryName) {
          message.warning('请输入新测试套件名称');
          return;
        }

        const createRes = await suiteCreate({
          name: values.newLibraryName,
          role: values.description || '',
          projectId: getSelectedProject()
        });

        if (createRes?.data.Tag !== 1) {
          throw new Error(createRes?.data.message || '创建测试套件失败');
        }

        targetSuiteId = createRes.data.Data;
        message.success('测试套件创建成功');
      }

      // 准备完整的测试用例数据
      const testCasesData = selectedRows.map(row => ({
        id: row.Id || row.id,
        testId: row.TestId,
        testName: row.TestName,
        testCaseDetail: row.TestCaseDetail
      }));

      const res = await addTestCaseToSuiteFromLibrary({
        testCaseIds: selectedIds,
        targetsuiteId: [targetSuiteId],
        testCases: testCasesData // 传递完整数据
      });

      if (res?.data.Tag !== 1) {
        throw new Error(res.data.message || '添加测试用例失败');
      }

      message.success('操作成功');
      setIsBatchModalVisible(false);
      setSelectedIds([]);
      setSelectedRowKeys([]);
      setSelectedRows([]); // 清空选中行数据
      refresh?.();
      refreshTestSuites?.();
    } catch (error: any) {
      message.error(error.message || '操作失败，请重试');
      console.error(error);
    }
  };

  // 动态生成批量操作表单字段
  const getBatchFormFields = (): BatchFieldConfig[] => {
    const baseFields: BatchFieldConfig[] = [
      {
        name: "optionType",
        label: "Select or Create",
        type: "radio",
        placeholder: "Please choose or create a library",
        rules: [{ required: true, message: "Please choose an option" }],
        options: [
          { label: "Select a suite", value: "select" },
          { label: "Create a suite", value: "create" }
        ],
        customRender: (
          <div style={{ display: 'flex', gap: '24px', padding: '8px 0' }}>
            <label style={{ display: 'flex', alignItems: 'center' }}>
              <input
                type="radio"
                name="optionType"
                value="select"
                checked={batchFormValues.optionType === 'select'}
                onChange={() => setBatchFormValues({
                  ...batchFormValues,
                  optionType: 'select',
                  newLibraryName: ''
                })}
                style={{ marginRight: '8px' }}
              />
              Select a suite
            </label>
            <label style={{ display: 'flex', alignItems: 'center' }}>
              <input
                type="radio"
                name="optionType"
                value="create"
                checked={batchFormValues.optionType === 'create'}
                onChange={() => setBatchFormValues({
                  ...batchFormValues,
                  optionType: 'create',
                  libraryId: ''
                })}
                style={{ marginRight: '8px' }}
              />
              Create a suite
            </label>
          </div>
        )
      }
    ];

    if (batchFormValues.optionType === 'select') {
      return [
        ...baseFields,
        {
          name: "libraryId",
          label: "Test Case Suite",
          type: "select",
          placeholder: "Please select a Suite",
          rules: [{ required: true, message: "Please select a Suite" }],
          options: suiteOptions
        }
      ];
    } else {
      return [
        ...baseFields,
        {
          name: "newLibraryName",
          label: "Test Case Suite Name",
          type: "text",
          placeholder: "Please enter a library name. eg: xxx Test Cases V1",
          rules: [{ required: true, message: "Please enter a library name" }]
        },
        {
          name: "description",
          label: "Role",
          type: "text",
          placeholder: "Please enter role. eg: Testing Engineer",
          rules: [{ required: true, message: "Please enter description" }]
        }
      ];
    }
  };

  const columns = [
    {
      title: 'Test Case ID',
      dataIndex: 'TestId',
      key: 'TestId',
      width: 250,
    },
    {
      title: 'Test Case Name',
      dataIndex: 'TestName',
      key: 'TestName',
      width: 250,
    },
    {
      title: 'Test Steps',
      dataIndex: 'TestCaseDetail',
      key: 'TestCaseDetail',
      width: 250,
      render: (text: string, record: TestCase) => (
        <div>
          <div
            style={{
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              WebkitLineClamp: 3,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              cursor: 'pointer',
              position: 'relative'
            }}
            dangerouslySetInnerHTML={{ __html: text || '' }} />
          <Button
            type="link"
            className='moreBtn'
            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
            onClick={() => openDetailBottomDrawer(`Test Steps - ${record.TestName}`, text || '')}
          />
        </div>
      ),
    },
    {
      title: 'Expected Results',
      dataIndex: 'ExpectedResult',
      key: 'ExpectedResult',
      width: 250,
      render: (text: string, record: TestCase) => (
        <div>
          <div
            style={{
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              WebkitLineClamp: 3,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              cursor: 'pointer',
              position: 'relative'
            }}
            dangerouslySetInnerHTML={{ __html: text || '' }} />
          <Button
            type="link"
            className='moreBtn'
            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
            onClick={() => openDetailBottomDrawer(`Expected Results - ${record.TestName}`, text || '')}
          />
        </div>
      ),
    },
    {
      title: 'Actual Results',
      dataIndex: 'ActualResult',
      key: 'ActualResult',
      width: 250,
    },
    {
      title: 'Module',
      dataIndex: 'Module',
      key: 'Module',
      width: 250,
    },
    {
      title: 'Priority',
      dataIndex: 'Priority',
      key: 'Priority',
      width: 250,
    },
    {
      title: 'Preconditions',
      dataIndex: 'Precondition',
      key: 'Precondition',
      width: 250,
      render: (_: string, record: TestCase) => {
        const text = record.Precondition ?? record.preconditions ?? '';
        return (
          <div>
            <div
              style={{
                display: '-webkit-box',
                WebkitBoxOrient: 'vertical',
                WebkitLineClamp: 3,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                cursor: 'pointer',
                position: 'relative'
              }}
              dangerouslySetInnerHTML={{ __html: text || '' }} />
            <Button
              type="link"
              className='moreBtn'
              icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
              onClick={() => openDetailBottomDrawer(`Preconditions - ${record.TestName}`, text || '')}
            />
          </div>
        );
      },
    },
    {
      title: 'Test Phase',
      dataIndex: 'TestPhase',
      key: 'TestPhase',
      width: 200,
      render: (testPhase: string, record: TestCase) => {
        const testPhaseOptions = [
          { value: 'Unit Testing', label: 'Unit Testing', color: '#5ED895' },
          { value: 'Integration Testing', label: 'Integration Testing', color: '#F7CD5A' },
          { value: 'System Testing', label: 'System Testing', color: '#B5D15F' },
          { value: 'Acceptance Testing', label: 'Acceptance Testing', color: '#5CC4ED' }
        ];

        const testPhaseArray = typeof testPhase === 'string' && testPhase.trim() !== ''
          ? testPhase.split(',').map(item => item.trim())
          : [];

        // 检查是否有不在选项中的值
        const hasUnknownValues = testPhaseArray.some(phase =>
          !testPhaseOptions.find(option => option.value === phase)
        );

        // 如果有值但不在选项中，显示为文本
        if (testPhase && hasUnknownValues) {
          return <span style={{ color: '#999' }}>{testPhase}</span>;
        }

        return (
          <Select
            mode="multiple"
            value={testPhaseArray}
            placeholder="Select Test Phase"
            style={{ width: '100%' }}
            allowClear
            onChange={(values: string[]) => {
              // 将数组转换为逗号分隔的字符串
              const stringValue = values.join(', ');

              // 更新本地数据
              const updatedData = localData.map(item => {
                const itemId = item.Id || item.id;
                const recordId = record.Id || record.id;

                if (itemId === recordId) {
                  return { ...item, TestPhase: stringValue };
                }
                return item;
              });

              // 更新本地状态
              setLocalData(updatedData);
              console.log('updatedData', updatedData);
              // 通知父组件数据已更新
              if (onDataUpdate) {
                onDataUpdate(updatedData);
              }
            }}
          >
            {testPhaseOptions.map(option => (
              <Select.Option key={option.value} value={option.value}>
                <Tag color={option.color}>{option.label}</Tag>
              </Select.Option>
            ))}
          </Select>
        );
      },
    },
    {
      title: 'Test Date',
      dataIndex: 'BaseCreateTime',
      key: 'BaseCreateTime',
      width: 250,
    },

    {
      title: 'Operation',
      key: 'operation',
      fixed: 'right' as const,
      width: 250,
      render: (_: any, record: TestCase) => (
        <div>
          <span style={{ color: "#006BD3", cursor: 'pointer' }} onClick={() => handleAddToSuite(record)}>
            <EditOutlined /> edit
          </span>
        </div>
      ),
    },
  ];

  // 行内操作按钮 - 打开编辑抽屉
  const handleAddToSuite = (record: TestCase) => {
    setEditingRecord(record);
    // 设置表单初始值
    const testPhaseArray = record.TestPhase ? record.TestPhase.split(',').map(item => item.trim()) : [];
    editForm.setFieldsValue({
      TestName: record.TestName || '',
      TestCaseDetail: record.TestCaseDetail || '',
      ExpectedResult: record.ExpectedResult || '',
      Module: record.Module || '',
      preconditions: record.Precondition ?? record.preconditions ?? '',
      TestPhase: testPhaseArray
    });
    setEditDrawerVisible(true);
  };

  // 保存编辑的测试用例
  const handleSaveEdit = async () => {
    try {
      const values = await editForm.validateFields();

      if (!editingRecord) {
        message.error('未找到编辑记录');
        return;
      }

      // 更新记录（表单字段 preconditions 与列表/API 字段 Precondition 对齐）
      const updatedRecord = {
        ...editingRecord,
        ...values,
        Precondition: values.preconditions ?? '',
        preconditions: values.preconditions ?? '',
      };

      // 更新本地数据
      const updatedData = localData.map(item => {
        const itemId = item.Id || item.id;
        const editingId = editingRecord.Id || editingRecord.id;

        if (itemId === editingId) {
          return updatedRecord;
        }
        return item;
      });

      // 更新本地状态
      setLocalData(updatedData);

      // 通知父组件数据已更新
      if (onDataUpdate) {
        onDataUpdate(updatedData);
      }

      message.success('successfully saved');
      setEditDrawerVisible(false);
      setEditingRecord(null);
      editForm.resetFields();

      // 如果没有onDataUpdate回调，则调用refresh刷新数据
      if (!onDataUpdate) {
        refresh?.();
      }
    } catch (error) {
      console.error('保存失败:', error);
      message.error('保存失败，请检查输入内容');
    }
  };

  // 取消编辑
  const handleCancelEdit = () => {
    setEditDrawerVisible(false);
    setEditingRecord(null);
    editForm.resetFields();
  };

  // 合并行选择配置 - 优先使用父组件传递的配置
  const tableRowSelection = isFromUpload
    ? {
      ...rowSelection,
      disabled: false, // 确保上传模式下行选择可用
      // 增强：处理选中行数据
      onChange: (selectedRowKeys: React.Key[], selectedRows: TestCase[]) => {
        // 保存完整的选中行数据
        setSelectedRows(selectedRows);
        setSelectedIds(selectedRows.map(row => row.Id || row.id || ''));
        setSelectedRowKeys(selectedRowKeys);

        // 调用父组件回调
        if (rowSelection?.onChange) {
          rowSelection.onChange(selectedRowKeys, selectedRows);
        }

        // 传递完整数据给父组件
        if (onRowsSelected) {
          onRowsSelected(selectedRows);
        }
      }
    }
    : rowSelection || {
      selectedRowKeys,
      // 修复：添加类型定义
      onChange: (_selectedRowKeys: React.Key[], selectedRows: TestCase[]) => {
        const ids = selectedRows
          .map((row: TestCase) => row.Id || row.id)
          .filter((id): id is string => Boolean(id));

        // 保存完整的选中行数据
        setSelectedRows(selectedRows);
        setSelectedRowKeys(ids);
        setSelectedIds(ids);

        // 传递完整数据给父组件
        if (onRowsSelected) {
          onRowsSelected(selectedRows);
        }
      },
      getCheckboxProps: (record: TestCase) => ({
        disabled: record.TestName === 'Disabled User',
      }),
    };

  return (
    <>
      <Table
        columns={columns}
        dataSource={localData}
        rowKey={record => record.Id || record.TestId || `temp-${record.id || Math.random().toString(36).substr(2, 9)}`}
        pagination={false}
        scroll={{ x: 2000, y: 'calc(120vh - 300px)' }}
        bordered
        rowSelection={tableRowSelection}
        style={{ flex: 1, background: '#fff' }}
        loading={false}
        className="test-case-table"
      />

      <CustomPagination
        align='start'
        current={current}
        pageSize={pageSize}
        total={total}
        onChange={onChangePage}
      />

      {/* 弹窗组件 */}
      <BatchActionModal
        title="Batch Add to Test Suite"
        visible={isBatchModalVisible}
        onOk={handleBatchAddToSuite}
        onCancel={() => {
          setIsBatchModalVisible(false);
          setSelectedIds([]);
          setSelectedRowKeys([]);
          setSelectedRows([]); // 清空选中行数据
        }}
        confirmText="Confirm"
        fields={getBatchFormFields()}
        values={batchFormValues}
        onChange={(values) => setBatchFormValues(values as any)}
      />


      {/* 固定在底部的弹框 */}
      <div
        style={{
          ...styles.bottomDrawer,
          ...(bottomDrawerVisible ? styles.bottomDrawerOpen : {})
        }}
      >
        <div style={styles.bottomDrawerHeader}>
          <h3>{bottomDrawerTitle}</h3>
          <CloseOutlined
            style={styles.bottomDrawerCloseBtn}
            onClick={() => setBottomDrawerVisible(false)}
          />
        </div>
        <div
          style={styles.bottomDrawerContent}
          dangerouslySetInnerHTML={{ __html: bottomDrawerContent || '' }}
        />
      </div>

      {/* 修改标签 */}
      {isTagNameDrawerVisible && (
        <div className='tagNameDrawer' >
          <div className='tagNameTitle'>Tag Name</div>
          <div className="">
            <Input
              placeholder="please input tag name"
              value={tagName}
              onChange={(e) => setTagName(e.target.value)}
            />
          </div>
          <div className='tagFooter' >
            <div className='tagCancel' onClick={() => toggleTagNameDrawer(false)}>Cancel</div>
            <div className='tagConfirm' onClick={() => handleCreateOrUpdateTest()}>Confirm</div>
          </div>
        </div>
      )}

      {/* 右侧编辑抽屉 */}
      <Drawer
        title={`edit`}
        placement="right"
        width={600}
        open={editDrawerVisible}
        onClose={handleCancelEdit}
        extra={
          <div style={{ display: 'flex', gap: '8px' }}>
            <Button onClick={handleCancelEdit}>Cancel</Button>
            <Button type="primary" onClick={handleSaveEdit}>Save</Button>
          </div>
        }
      >
        <Form
          form={editForm}
          layout="vertical"
          style={{ height: '100%' }}
        >
          <Form.Item
            name="TestName"
            label="Test Name"
            rules={[{ required: true, message: 'Please enter test case name' }]}
          >
            <Input placeholder="Please enter test case name" />
          </Form.Item>

          <Form.Item
            name="TestCaseDetail"
            label="Test Case Detail"
            rules={[{ required: true, message: 'Please enter test steps' }]}
          >
            <Input.TextArea
              rows={6}
              placeholder="Please enter detailed test steps"
            />
          </Form.Item>

          <Form.Item
            name="ExpectedResult"
            label="Expected Result"
            rules={[{ required: true, message: 'Please enter expected result' }]}
          >
            <Input.TextArea
              rows={4}
              placeholder="Please enter expected result"
            />
          </Form.Item>

          <Form.Item
            name="Module"
            label="Module"
            rules={[{ required: true, message: 'Please enter module name' }]}
          >
            <Input placeholder="Please enter module name" />
          </Form.Item>

          <Form.Item
            name="preconditions"
            label="Preconditions"
            rules={[{ required: true, message: 'Please enter preconditions' }]}
          >
            <Input.TextArea
              rows={4}
              placeholder="Please enter preconditions"
            />
          </Form.Item>

          <Form.Item
            name="TestPhase"
            label="Test Phase"
            rules={[{ required: false, message: 'Please select test phase' }]}
            normalize={(value) => {
              // 如果是数组，转换为逗号分隔的字符串
              if (Array.isArray(value)) {
                return value.join(', ');
              }
              return value;
            }}
            getValueFromEvent={(value) => {
              // 表单接收数组值但存储为字符串
              return value;
            }}
            getValueProps={(value) => {
              // 将字符串转换为数组供Select组件使用
              if (typeof value === 'string' && value) {
                return { value: value.split(',').map(item => item.trim()) };
              }
              return { value: value || [] };
            }}
          >
            <Select
              mode="multiple"
              placeholder="Select Test Phase"
              style={{ width: '100%' }}
              allowClear
            >
              <Select.Option value="Unit Testing">
                <Tag color="#5ED895">Unit Testing</Tag>
              </Select.Option>
              <Select.Option value="Integration Testing">
                <Tag color="#F7CD5A">Integration Testing</Tag>
              </Select.Option>
              <Select.Option value="System Testing">
                <Tag color="#B5D15F">System Testing</Tag>
              </Select.Option>
              <Select.Option value="Acceptance Testing">
                <Tag color="#5CC4ED">Acceptance Testing</Tag>
              </Select.Option>
            </Select>
          </Form.Item>
        </Form>
      </Drawer>
    </>
  );
};

export default TestCaseTable;
