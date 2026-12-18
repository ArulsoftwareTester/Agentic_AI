import React, { useState, useEffect, useRef } from 'react';
import { Table, Button, Input, Select, Space, message, Drawer, Form, Tooltip, Switch } from 'antd';
import { DeleteOutlined, PlusOutlined, EditOutlined, EllipsisOutlined, CloseOutlined, SaveOutlined } from '@ant-design/icons';
import type { ColumnsType, TableRowSelection } from 'antd/es/table/interface';
import { useQuery } from 'react-query';
import dayjs from 'dayjs';
import CustomModal from '@/components/CustomModal/CustomModal';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import { CustomPagination } from '@/components/CustomPagination/CustomPagination';
import {
  TerminologyCreateOrUpdate,
  TerminologyDelete,
  TerminologyGet,
  TerminologyGetList,
  CreateOrUpdateIntent
} from '@/api/projectApi';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';
import './index.less';

interface TerminologyItem {
  Id: string;
  ProjectId: string;
  Word: string;
  Explaination: string;
  IsTool: boolean;
  IsIntent: boolean;
  MCPTool: number;
  FirstChar: string;
  BaseVersion: number;
  BaseModifyTime: string;
  BaseModifierId: number;
  BaseCreateTime: string;
  BaseCreatorId: number;
  Token: string | null;
  CaseId?: string;
  TestId?: string;
  SuiteName?: string;
}

interface SearchConditions {
  word: string;
  explaination: string;
  isTool: boolean | null;
  isIntent: boolean | null;
  pageSize: number;
  pageIndex: number;
}

interface FormData {
  word: string;
  explaination: string;
  mcpTool: number;
  isIntune: boolean;
}

function rowIsIntent(record: TerminologyItem): boolean {
  const r = record as TerminologyItem & { isIntent?: boolean };
  return r.IsIntent === true || r.isIntent === true;
}

const Terminology: React.FC<{ projectId?: number | string }> = ({ projectId }) => {
  const [form] = Form.useForm();
  const editMcpToolRef = useRef<number>(3);

  // P-OntologyMerge: allow Terminology to be embedded in OntologyBrowser's
  // Glossary tab by passing an explicit projectId. Fall back to the global
  // localStorage selector when used standalone (legacy /terminology route).
  const getSelectedProject = () => {
    if (projectId !== undefined && projectId !== null && projectId !== '') {
      return projectId;
    }
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  const [searchConditions, setSearchConditions] = useState<SearchConditions>({
    word: '',
    explaination: '',
    isTool: null,
    isIntent: null,
    pageSize: 50,
    pageIndex: 1,
  });

  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);

  const [drawerVisible, setDrawerVisible] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const [formInitialValues, setFormInitialValues] = useState<FormData>({
    word: '',
    explaination: '',
    mcpTool: 3,
    isIntune: false
  });

  const [deleteModalVisible, setDeleteModalVisible] = useState(false);
  const [deletingIds, setDeletingIds] = useState<string[]>([]);

  const [detailDrawerVisible, setDetailDrawerVisible] = useState(false);
  const [detailDrawerTitle, setDetailDrawerTitle] = useState('');
  const [detailDrawerContent, setDetailDrawerContent] = useState('');

  useEffect(() => {
    if (drawerVisible) {
      setTimeout(() => {
        console.log('设置表单初始值:', formInitialValues);
        form.setFieldsValue(formInitialValues);
      }, 0);
    }
  }, [drawerVisible, formInitialValues, form]);

  const formatTextWithLineBreaks = (text: string) => {
    return text.replace(/\n/g, '<br>');
  };

  const openDetailDrawer = (content: string, title: string) => {
    setDetailDrawerTitle(title);
    setDetailDrawerContent(formatTextWithLineBreaks(content || ''));
    setDetailDrawerVisible(true);
  };

  // Resolve once per render so the query key stays stable within a render.
  const currentProjectId = getSelectedProject();

  const {
    data: listData,
    isLoading,
    refetch: refetchList
  } = useQuery(
    ['terminologyList', searchConditions, currentProjectId],
    async () => {
      const params: any = {
        pageSize: searchConditions.pageSize,
        pageIndex: searchConditions.pageIndex,
        projectId: currentProjectId,
      };

      if (searchConditions.word) {
        params.word = searchConditions.word;
      }

      if (searchConditions.explaination) {
        params.explaination = searchConditions.explaination;
      }

      if (searchConditions.isIntent === true || searchConditions.isIntent === false) {
        params.isIntent = Boolean(searchConditions.isIntent);
      }

      const response = await TerminologyGetList(params);
      return response.data;
    },
    {
      enabled: !!currentProjectId,
    }
  );

  const columns: ColumnsType<TerminologyItem> = [
    {
      title: 'Word',
      dataIndex: 'Word',
      key: 'Word',
      width: 150,
    },
    {
      title: 'Explanation',
      dataIndex: 'Explaination',
      key: 'Explaination',
      width: 400,
      render: (text: string, record: TerminologyItem) => (
        <div style={{ position: 'relative' }}>
          <div
            style={{
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              WebkitLineClamp: 3,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              cursor: 'pointer',
              position: 'relative',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word'
            }}
          >
            {text || ''}
          </div>
          <Button
            type="link"
            className='moreBtn'
            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
            onClick={() => openDetailDrawer(text, `Explanation - ${record.Word}`)}
          />
        </div>
      ),
    },
    {
      title: 'Test Case ID',
      dataIndex: 'TestcaseId',
      key: 'TestcaseId',
      width: 120,
      render: (text: string | number) => text || '-',
    },
    {
      title: 'Suite Name',
      dataIndex: 'SuiteName',
      key: 'SuiteName',
      width: 150,
      render: (text: string) => text || '-',
    },
    {
      title: 'Is Intent',
      dataIndex: 'IsIntent',
      key: 'IsIntent',
      width: 110,
      render: (val: boolean) => {
        if (!val) return null;
        return (
          <span
            style={{
              display: 'inline-block',
              padding: '2px 14px',
              borderRadius: '20px',
              background: 'linear-gradient(135deg, #a78bfa 0%, #6d5fd6 100%)',
              color: '#fff',
              fontWeight: 600,
              fontSize: '13px',
              letterSpacing: '0.5px',
              lineHeight: '22px',
            }}
          >
            Intent
          </span>
        );
      },
    },
    {
      title: 'Created Time',
      dataIndex: 'BaseCreateTime',
      key: 'BaseCreateTime',
      width: 180,
      render: (time: string) => time ? dayjs(time).format('YYYY-MM-DD HH:mm') : '-',
    },
    {
      title: 'Operation',
      key: 'operation',
      width: 150,
      fixed: 'right',
      render: (_: any, record: TerminologyItem) => {
        const intentLocked = rowIsIntent(record);
        return (
          <Space size="middle">
            {intentLocked ? (
              <Tooltip title="Intent terminology cannot be edited">
                <span>
                  <Button type="link" className="operation-link" disabled icon={<EditOutlined />} style={{ padding: 0 }}>
                    Edit
                  </Button>
                </span>
              </Tooltip>
            ) : (
              <Button
                type="link"
                className="operation-link"
                icon={<EditOutlined />}
                style={{ padding: 0 }}
                onClick={() => handleEdit(record.Id)}
              >
                Edit
              </Button>
            )}
            <a onClick={() => handleDeleteClick([record.Id])} className="operation-link">
              <DeleteOutlined /> Delete
            </a>
          </Space>
        );
      },
    },
  ];

  const handleSearch = () => {
    setSearchConditions(prev => ({ ...prev, pageIndex: 1 }));
  };

  const handleReset = () => {
    setSearchConditions({
      word: '',
      explaination: '',
      isTool: null,
      isIntent: null,
      pageSize: 50,
      pageIndex: 1,
    });
  };

  const handleAdd = () => {
    setEditingId(null);
    editMcpToolRef.current = 3;
    setFormInitialValues({
      word: '',
      explaination: '',
      mcpTool: 3,
      isIntune: false
    });
    setDrawerVisible(true);
  };

  const handleEdit = async (id: string) => {
    try {
      const response = await TerminologyGet({ params: { id } });
      if (response.data && response.data.Data) {
        const data = response.data.Data as TerminologyItem & { isIntent?: boolean };
        console.log('Editing raw data:', data);

        if (data.IsIntent === true || data.isIntent === true) {
          message.warning('Intent terminology cannot be edited');
          return;
        }

        let mcpToolValue = data.MCPTool;
        if (typeof mcpToolValue === 'string') {
          mcpToolValue = parseInt(mcpToolValue, 10);
        }
        if (![0, 1, 2, 3].includes(mcpToolValue)) {
          mcpToolValue = 3;
        }

        editMcpToolRef.current = mcpToolValue;

        setFormInitialValues({
          word: data.Word || '',
          explaination: data.Explaination || '',
          mcpTool: mcpToolValue,
          isIntune: false
        });

        setEditingId(id);
        setDrawerVisible(true);
      }
    } catch (error) {
      console.error('加载术语详情失败:', error);
      message.error('Failed to load terminology details');
    }
  };

  const handleDeleteClick = (ids: string[]) => {
    setDeletingIds(ids);
    setDeleteModalVisible(true);
  };

  const handleBatchDelete = () => {
    if (selectedRowKeys.length === 0) {
      message.warning('Please select items to delete');
      return;
    }
    handleDeleteClick(selectedRowKeys as string[]);
  };

  const handleDeleteConfirm = async () => {
    try {
      const idsString = deletingIds.map((id) => String(id)).join(',');
      const response = await TerminologyDelete({ ids: idsString });
      if (response.data?.Tag === 1) {
        message.success('Deleted successfully');
        setDeleteModalVisible(false);
        setDeletingIds([]);
        setSelectedRowKeys([]);
        refetchList();
      } else {
        message.error(response.data?.Message || 'Failed to delete');
      }
    } catch (error) {
      message.error('Failed to delete');
    }
  };

  const handleSave = async () => {
    try {
      console.log('开始表单验证...');

      const currentValues = form.getFieldsValue();
      console.log('当前表单值（手动获取）:', currentValues);

      if (editingId) {
        await form.validateFields(['word', 'explaination']);
      } else {
        await form.validateFields();
      }
      const values = form.getFieldsValue();
      console.log('表单验证通过，值:', values);

      if (!values.word || !values.explaination) {
        console.error('关键字段缺失:', values);
        message.error('Please fill in all required fields');
        return;
      }

      if (values.isIntune) {
        const intentParams = {
          id: null,
          token: '',
          baseCreateTime: new Date().toISOString(),
          baseCreatorId: 0,
          baseVersion: 0,
          baseModifyTime: new Date().toISOString(),
          baseModifierId: 0,
          baseIsDelete: 0,
          testcaseId: 0,
          intentName: values.word.trim(),
          role: '',
          testStep: values.explaination.trim(),
        };

        console.log('Intent API参数:', intentParams);

        const res = await CreateOrUpdateIntent(intentParams);
        if (res.data.Tag === 1) {
          message.success('Created successfully');
          setDrawerVisible(false);
          form.resetFields();
          setEditingId(null);
          editMcpToolRef.current = 3;
          refetchList();
        } else {
          message.error(res.data?.Message || 'Save failed');
        }
      } else {
        const params: any = {
          projectId: getSelectedProject(),
          word: values.word.trim(),
          explaination: values.explaination.trim(),
          mcpTool: editingId ? editMcpToolRef.current : values.mcpTool,
        };

        if (editingId) {
          params.id = editingId;
        } else {
          params.id = null;
        }

        console.log('API参数:', params);

        const res = await TerminologyCreateOrUpdate(params);
        if (res.data.Tag === 1) {
          message.success(editingId ? 'Updated successfully' : 'Created successfully');
          setDrawerVisible(false);
          form.resetFields();
          setEditingId(null);
          editMcpToolRef.current = 3;
          refetchList();
        } else {
          message.error(res.data?.Message || 'Save failed');
        }
      }

    } catch (error: any) {
      console.error('保存错误详情:', error);

      if (error.errorFields) {
        console.error('验证失败的字段:', error.errorFields);

        const fieldErrors = error.errorFields.map((field: any) => ({
          name: field.name,
          errors: field.errors
        }));
        console.error('字段错误详情:', fieldErrors);

        const firstError = error.errorFields[0];
        if (firstError.errors && firstError.errors.length > 0) {
          message.error(firstError.errors[0]);
        } else {
          message.error('Please fill in all required fields');
        }
      } else {
        message.error('Failed to save: ' + (error.message || 'Unknown error'));
      }
    }
  };

  const handleCancel = () => {
    setDrawerVisible(false);
    form.resetFields();
    setEditingId(null);
    editMcpToolRef.current = 3;
  };

  const rowSelection: TableRowSelection<TerminologyItem> = {
    selectedRowKeys,
    onChange: (selectedKeys: React.Key[]) => {
      setSelectedRowKeys(selectedKeys);
    },
  };

  const handlePageChange = (page: number, pageSize: number) => {
    setSearchConditions(prev => ({
      ...prev,
      pageIndex: page,
      pageSize: pageSize,
    }));
  };

  const mcpToolOptions = [
    {
      value: 0,
      label: (
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <div style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            backgroundColor: '#ff4d4f',
            marginRight: '8px'
          }} />
          Need develop to MCP tool
        </div>
      )
    },
    {
      value: 1,
      label: (
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <div style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            backgroundColor: '#faad14',
            marginRight: '8px'
          }} />
          Developing to MCP tool
        </div>
      )
    },
    {
      value: 2,
      label: (
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <div style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            backgroundColor: '#52c41a',
            marginRight: '8px'
          }} />
          Already is MCP tool
        </div>
      )
    },
    {
      value: 3,
      label: (
        <div style={{ display: 'flex', alignItems: 'center' }}>
          <div style={{
            width: '8px',
            height: '8px',
            borderRadius: '50%',
            backgroundColor: '#1890ff',
            marginRight: '8px'
          }} />
          No need develop to MCP tool
        </div>
      )
    },
  ];

  return (
    <div className="terminology-container">
      <div className="terminology-search-panel">
        <div className="search-row">
          <div className="search-item">
            <label>Word</label>
            <Tooltip title="Enter word to search" placement="topLeft">
              <Input
                placeholder="word"
                value={searchConditions.word}
                onChange={(e) => setSearchConditions(prev => ({ ...prev, word: e.target.value }))}
                style={{ width: 200 }}
              />
            </Tooltip>
          </div>

          <div className="search-item">
            <label>Explanation</label>
            <Tooltip title="Enter explanation to search" placement="topLeft">
              <Input.TextArea
                placeholder="explanation"
                value={searchConditions.explaination}
                onChange={(e) => setSearchConditions(prev => ({ ...prev, explaination: e.target.value }))}
                autoSize={{ minRows: 1, maxRows: 30 }}
                style={{ width: 200 }}
              />
            </Tooltip>
          </div>

          <div className="search-item">
            <label>Is Intent</label>
            <Select
              placeholder="All"
              value={searchConditions.isIntent ?? undefined}
              onChange={(value) =>
                setSearchConditions((prev) => ({
                  ...prev,
                  isIntent: value === undefined || value === null ? null : Boolean(value),
                }))
              }
              style={{ width: 200 }}
              allowClear
            >
              <Select.Option value={true}>true</Select.Option>
              <Select.Option value={false}>false</Select.Option>
            </Select>
          </div>

          <div className="search-buttons">
            <Space>
              <Button
                onClick={handleReset}
                shape="round"
              >
                Reset
              </Button>
              <Button
                type="primary"
                shape="round"
                className={PRIMARY_CTA_GRADIENT_CLASS}
                style={primaryCtaButtonStyle}
                onClick={handleSearch}
              >
                Search
              </Button>
            </Space>
          </div>
        </div>
      </div>

      <div className="terminology-toolbar">
        <div className="toolbar-right">
          <Button
            shape="round"
            type="default"
            icon={<DeleteOutlined />}
            style={{ marginRight: 20 }}
            disabled={selectedRowKeys.length === 0}
            onClick={handleBatchDelete}
          >
            Delete
          </Button>
          <Button
            type="primary"
            shape="round"
            icon={<PlusOutlined />}
            className={PRIMARY_CTA_GRADIENT_CLASS}
            style={primaryCtaButtonStyle}
            onClick={handleAdd}
          >
            Add Terminology
          </Button>
        </div>
      </div>

      <div className="terminology-table">
        <Table
          rowSelection={rowSelection}
          columns={columns}
          dataSource={listData?.Data || []}
          loading={isLoading}
          rowKey="Id"
          pagination={false}
          scroll={{ x: '100%', y: 'calc(100vh - 340px)' }}
        />
      </div>

      <div className="terminology-pagination">
        <CustomPagination
          current={searchConditions.pageIndex}
          pageSize={searchConditions.pageSize}
          total={listData?.Total || 0}
          onChange={handlePageChange}
        />
      </div>

      <Drawer
        title={
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%' }}>
            <span>{editingId ? 'Edit Terminology' : 'Terminology'}</span>
            <div style={{ display: 'flex', gap: '8px' }}>
              <Button onClick={handleCancel} shape="round">
                Cancel
              </Button>
              <CommonButton
                onClick={handleSave}
                shape="round"
                icon={<SaveOutlined />}
              >
                Save
              </CommonButton>
              <Button
                type="text"
                icon={<CloseOutlined />}
                onClick={handleCancel}
                style={{ marginLeft: '8px' }}
              />
            </div>
          </div>
        }
        placement="right"
        width={600}
        onClose={handleCancel}
        open={drawerVisible}
        closable={false}
        footer={null}
        forceRender={true}
      >
        <Form
          form={form}
          preserve={false}
          layout="horizontal"
          labelCol={{ span: 6, style: { textAlign: 'left', color: '#666', fontWeight: 'normal' } }}
          wrapperCol={{ span: 18 }}
          className="terminology-form"
          initialValues={formInitialValues}
        >
          <Form.Item
            label="Words"
            name="word"
            rules={[{
              required: true,
              message: 'Please input word e.g.Create project',
              validator: (_, value) => {
                if (!value || value.trim() === '') {
                  return Promise.reject(new Error('Please input word e.g.Create project'));
                }
                return Promise.resolve();
              }
            }]}
          >
            <Input
              placeholder="Please input word e.g.Create project"
              allowClear
            />
          </Form.Item>

          <Form.Item
            label="Description"
            name="explaination"
            rules={[{
              required: true,
              message: 'Please input explanation or code',
              validator: (_, value) => {
                if (!value || value.trim() === '') {
                  return Promise.reject(new Error('Please input explanation or code'));
                }
                return Promise.resolve();
              }
            }]}
          >
            <Input.TextArea
              rows={10}
              placeholder="Please input explanation or code"
              allowClear
            />
          </Form.Item>

          <Form.Item
            label="Is Intent"
            name="isIntune"
            valuePropName="checked"
          >
            <Switch />
          </Form.Item>

          {!editingId && (
            <Form.Item
              label="MCP Tool"
              name="mcpTool"
              rules={[{ required: true, message: 'Please select MCP Tool' }]}
            >
              <Select placeholder="Please select MCP Tool">
                {mcpToolOptions.map(option => (
                  <Select.Option key={option.value} value={option.value}>
                    {option.label}
                  </Select.Option>
                ))}
              </Select>
            </Form.Item>
          )}
        </Form>
      </Drawer>

      <CustomModal
        visible={deleteModalVisible}
        title="Really Delete?"
        content="The terminology will be deleted"
        onConfirm={handleDeleteConfirm}
        onCancel={() => {
          setDeleteModalVisible(false);
          setDeletingIds([]);
        }}
      />

      <div
        className={`detail-drawer ${detailDrawerVisible ? 'detail-drawer-open' : ''}`}
      >
        <div className="detail-drawer-header">
          <h3>{detailDrawerTitle}</h3>
          <CloseOutlined
            className="detail-drawer-close-btn"
            onClick={() => setDetailDrawerVisible(false)}
          />
        </div>
        <div
          className="detail-drawer-content"
          dangerouslySetInnerHTML={{ __html: detailDrawerContent || '' }}
        />
      </div>
    </div>
  );
};

export default Terminology;
