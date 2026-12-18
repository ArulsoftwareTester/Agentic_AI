import React, { useState, useEffect } from 'react';
import { Input, List, Typography, Button, Modal, Form, Switch, message } from 'antd';
import { SearchOutlined, PlusCircleOutlined, EditOutlined, VerticalAlignTopOutlined, DeleteOutlined } from '@ant-design/icons';
import { SaveFormJsonEnvironment, GetFormJsonEnvironment, DeleteFormJsonEnvironment } from '../../../../api/projectApi';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';
import CustomModal from '../../../../components/CustomModal/CustomModal';
import styles from './EnvironmentPanel.module.less';

const { Text } = Typography;

interface Environment {
  id: string;
  environmentName: string;
  description: string;
  targetServerURL: string;
  homePageURL: string;
  isDefault: boolean;
  // 其他可选字段
  token?: string;
  baseCreateTime?: string;
  baseCreatorId?: number;
  baseVersion?: number;
  baseModifyTime?: string;
  baseModifierId?: number;
  baseIsDelete?: number;
}

interface EnvironmentPanelProps {
  environments?: Environment[] | null;
  loading?: boolean;
  onEnvironmentClick?: (environment: Environment) => void;
  selectedId?: string | null;
  onEnvironmentAdded?: () => void; // 新增环境后的回调
  onSearchChange?: (value: string) => void;
  searchValue?: string;
}

const EnvironmentPanel: React.FC<EnvironmentPanelProps> = ({
  environments = [],
  loading = false,
  onEnvironmentClick,
  selectedId = null,
  onEnvironmentAdded,
  onSearchChange,
  searchValue = '',
}) => {
  const [isModalVisible, setIsModalVisible] = useState(false);
  const [isEditMode, setIsEditMode] = useState(false);
  const [editingEnvironment, setEditingEnvironment] = useState<Environment | null>(null);
  const [form] = Form.useForm();
  const [loading_submit, setLoadingSubmit] = useState(false);
  const [isDeleteModalVisible, setIsDeleteModalVisible] = useState(false);
  const [deletingEnvironment, setDeletingEnvironment] = useState<Environment | null>(null);
  const [deleteLoading, setDeleteLoading] = useState(false);

  // 如果有服务端搜索，直接使用传入的 environments，否则使用本地过滤
  const filteredEnvironments = Array.isArray(environments) ? environments : [];

  useEffect(() => {
    if (selectedId) {
      const element = document.getElementById(`env-${selectedId}`);
      if (element) {
        element.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [selectedId]);

  if (loading) {
    return <div>Loading...</div>;
  }

  const handleItemSelect = (item: Environment) => {
    onEnvironmentClick?.(item);
  };

  // 显示新增环境弹框
  const showModal = () => {
    setIsEditMode(false);
    setEditingEnvironment(null);
    setIsModalVisible(true);
  };

  // 关闭弹框
  const handleCancel = () => {
    setIsModalVisible(false);
    setIsEditMode(false);
    setEditingEnvironment(null);
    form.resetFields();
  };

  // 编辑环境
  const handleEditClick = async (e: React.MouseEvent, item: Environment) => {
    e.stopPropagation();
    try {
      const response = await GetFormJsonEnvironment({ id: item.id });
      const envData = response.data;
      console.log("=====envData", envData)

      setIsEditMode(true);
      setEditingEnvironment(item);
      setIsModalVisible(true);

      // 填充表单数据 - 注意字段名大小写
      form.setFieldsValue({
        environmentName: envData.EnvironmentName || item.environmentName,
        targetServerURL: envData.TargetServerURL || item.targetServerURL,
        homePageURL: envData.HomePageURL || item.homePageURL, // 修正：使用 HomePageURL
        description: envData.Description || item.description,
        isDefault: envData.IsDefault !== undefined ? envData.IsDefault : item.isDefault,
      });
    } catch (error) {
      console.error('获取环境详情失败:', error);
      message.error('获取环境详情失败，请重试');
    }
  };

  // 置顶环境
  const handlePinClick = (e: React.MouseEvent, item: Environment) => {
    e.stopPropagation();
    // TODO: 实现置顶功能
    message.info(`置顶环境 "${item.environmentName}" 功能待实现`);
  };

  // 删除环境
  const handleDeleteClick = (e: React.MouseEvent, item: Environment) => {
    e.stopPropagation();
    setDeletingEnvironment(item);
    setIsDeleteModalVisible(true);
  };

  // 确认删除
  const handleDeleteConfirm = async () => {
    if (!deletingEnvironment) return;

    try {
      setDeleteLoading(true);
      const res = await DeleteFormJsonEnvironment({ ids: deletingEnvironment.id.toString() });
      if (res.data.Tag === 1) {
        message.success(res.data.Message || '删除环境成功！');
        setIsDeleteModalVisible(false);
        setDeletingEnvironment(null);
        onEnvironmentAdded?.(); // 刷新环境列表
      }else{
        message.error(res.data.Message || '删除环境失败！');
        setIsDeleteModalVisible(false);
      }
    } catch (error) {
      console.error('删除环境失败:', error);
      message.error('删除环境失败，请重试');
    } finally {
      setDeleteLoading(false);
    }
  };

  // 取消删除
  const handleDeleteCancel = () => {
    setIsDeleteModalVisible(false);
    setDeletingEnvironment(null);
  };

  // 确认新增/编辑环境
  const handleConfirm = async () => {
    try {
      const values = await form.validateFields();
      setLoadingSubmit(true);

      const projectString = localStorage.getItem('selectedProject');
      const params = {
        environmentName: values.environmentName,
        projectId: projectString ? JSON.parse(projectString) : 0,
        targetServerURL: values.targetServerURL,
        homePageURL: values.homePageURL, // 注意这里是小写
        description: values.description || '',
        isDefault: values.isDefault || false,
        ...(isEditMode && editingEnvironment ? { id: editingEnvironment.id } : {}),
      };
      console.log("=====params", params)
      await SaveFormJsonEnvironment(params);
      message.success(isEditMode ? '环境修改成功！' : '环境添加成功！');
      setIsModalVisible(false);
      setIsEditMode(false);
      setEditingEnvironment(null);
      form.resetFields();
      onEnvironmentAdded?.(); // 调用回调刷新环境列表
    } catch (error) {
      console.error(isEditMode ? '修改环境失败:' : '添加环境失败:', error);
      message.error(isEditMode ? '修改环境失败，请重试' : '添加环境失败，请重试');
    } finally {
      setLoadingSubmit(false);
    }
  };

  return (
    <div className={`sidebar ${styles.environmentPanel}`}>
      <div className={styles.topSection}>
        <Input
          suffix={<SearchOutlined className={styles.searchIcon} />}
          placeholder="Search environment"
          value={searchValue}
          onChange={(e) => onSearchChange?.(e.target.value)}
          className={styles.searchInput}
          style={{marginTop:'10px'}}
        />
        <Button type="default" style={{ width: '100%',marginTop:'0px' }} className={styles.newEnvironmentButton} onClick={showModal}>
          <PlusCircleOutlined /> New Environment
        </Button>
      </div>

      <div className={styles.listSection}>
        <List
          dataSource={filteredEnvironments}
          className={styles.envListScroll}
          style={{ flex: 1, overflow: 'auto' }}
          renderItem={(item) => (
            <List.Item
              key={item.id}
              onClick={() => handleItemSelect(item)}
              style={{ cursor: 'pointer', padding: 0, marginBottom: 8 }}
              className={styles.listItem}
            >
              <List.Item.Meta
                className={`ai-testing-list-item-meta ${item.id === selectedId ? 'highlighted' : ''} ellipsis-text ${styles.listItemMeta}`}
                title={
                  <div className={styles.envTitle} id={`env-${item.id}`}>
                    <span className={styles.envName}>{item.environmentName}</span>
                    {item.isDefault && <span className={styles.defaultBadge}>Default environment</span>}
                  </div>
                }
                description={
                  <>
                    <Text ellipsis>{item.description}</Text>
                    <div
                      style={{
                        marginTop: 4,
                        whiteSpace: 'nowrap',
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                      }}
                    >
                      <Text type="secondary" style={{ fontSize: '12px' }}>
                        {item.targetServerURL}
                      </Text>
                    </div>
                    {item.id === selectedId && (
                      <div
                        className={`suite-actions ${styles.suiteActions}`}
                        style={{
                          display: 'flex',
                          justifyContent: 'flex-end',
                          gap: 12,
                          marginTop: 6,
                          paddingRight: 6,
                        }}
                      >
                        <span
                          style={{ cursor: 'pointer' }}
                          onClick={(e) => handleEditClick(e, item)}
                          className={styles.actionIcon}
                        >
                          <EditOutlined />
                        </span>
                        <span style={{ cursor: 'pointer' }} onClick={(e) => handlePinClick(e, item)} className={styles.actionIcon}>
                          <VerticalAlignTopOutlined />
                        </span>
                        <span style={{ cursor: 'pointer' }} onClick={(e) => handleDeleteClick(e, item)} className={styles.deleteIcon}>
                          <DeleteOutlined />
                        </span>
                      </div>
                    )}
                  </>
                }
              />
            </List.Item>
          )}
        />
      </div>

      {/* 新增/编辑环境弹框 */}
      <Modal
        title={isEditMode ? "Edit Environment" : "Add New Environment"}
        open={isModalVisible}
        onCancel={handleCancel}
        footer={[
          <Button key="cancel" onClick={handleCancel}>
            Cancel
          </Button>,
          <Button
            key="confirm"
            type="primary"
            className={PRIMARY_CTA_GRADIENT_CLASS}
            style={primaryCtaButtonStyle}
            loading={loading_submit}
            onClick={handleConfirm}
          >
            Confirm
          </Button>,
        ]}
        destroyOnHidden
      >
        <Form
          form={form}
          layout="vertical"
          initialValues={{
            isDefault: false,
          }}
        >
          <Form.Item
            label="Environment Name"
            name="environmentName"
            rules={[
              { required: true, message: 'Please input environment name!' },
              { max: 50, message: 'Environment name cannot exceed 50 characters!' },
            ]}
          >
            <Input placeholder="Please input environment name, eg: DEV" />
          </Form.Item>

          <Form.Item
            label="Target Server URL"
            name="targetServerURL"
            rules={[
              { required: true, message: 'Please input environment target server URL!' },
              { type: 'url', message: 'Please enter a valid URL!' },
            ]}
          >
            <Input placeholder="Please input environment target server URL" />
          </Form.Item>

          <Form.Item
            label="Home Page URL"
            name="homePageURL"
            rules={[
              { required: true, message: 'Please input environment home Page URL!' },
              { type: 'url', message: 'Please enter a valid URL!' },
            ]}
          >
            <Input placeholder="Please input environment home Page URL" />
          </Form.Item>

          <Form.Item
            label="Description"
            name="description"
          >
            <Input.TextArea
              placeholder="Please input description"
              rows={3}
              maxLength={200}
            />
          </Form.Item>

          <Form.Item
            label="Is Default Environment"
            name="isDefault"
            valuePropName="checked"
          >
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      {/* 删除确认弹框 */}
      <CustomModal
        visible={isDeleteModalVisible}
        title="Really Delete？"
        content={`The environment "${deletingEnvironment?.environmentName}" will be deleted`}
        onConfirm={handleDeleteConfirm}
        onCancel={handleDeleteCancel}
        confirmLoading={deleteLoading}
      />
    </div>
  );
};

export default EnvironmentPanel;