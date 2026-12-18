import React, { useEffect, useRef, useState } from 'react';
import { Modal, Form, Input, Select, Radio, Tabs, Row, Col } from 'antd';
import type { FieldConfig } from '@/types/field';
import { DeleteOutlined } from '@ant-design/icons';
import MCPToolsModal from '@/pages/SiteDetail/commponents/MCPToolsModal/MCPToolsModal';
import styles from './ActionModal.module.less';

const { Option } = Select;

interface ActionModalProps {
  title: string;
  visible: boolean;
  onOk: (values: Record<string, unknown>) => void;
  onCancel: () => void;
  onDelete: () => void;
  confirmText: string;
  fields: FieldConfig[];
  values?: Record<string, unknown>;
  onChange?: (values: Record<string, unknown>) => void;
}

const ActionModal: React.FC<ActionModalProps> = ({
  title,
  visible,
  onOk,
  onCancel,
  onDelete,
  confirmText,
  fields = [],
  values,
  onChange,
}) => {
  const [form] = Form.useForm();
  const [activeTab, setActiveTab] = useState('setting');
  const prevVisibleRef = useRef(false);

  useEffect(() => {
    if (visible && !prevVisibleRef.current) {
      setActiveTab('setting');
    }
    prevVisibleRef.current = visible;
  }, [visible]);

  useEffect(() => {
    if (!visible || activeTab !== 'setting') return;
    form.setFieldsValue(values || {});
  }, [visible, activeTab, values, form]);

  const handleOk = () => {
    form
      .validateFields()
      .then((formValues) => {
        onOk(formValues);
        form.resetFields();
      })
      .catch((error) => {
        console.error('表单校验失败:', error);
      });
  };

  const handleValuesChange = (_: unknown, allValues: Record<string, unknown>) => {
    onChange?.(allValues);
  };

  const handleCancel = () => {
    form.resetFields();
    onCancel();
  };

  const renderFieldItem = (field: FieldConfig) => {
    // 分组标题：整行展示，不渲染表单项
    if (field.type === 'groupTitle') {
      return <div className={styles.groupTitle}>{field.label}</div>;
    }

    const isRequired = field.rules?.some((rule) => rule.required);

    const label = (
      <span className={styles.fieldLabel}>
        {isRequired && <span className={styles.requiredMark}>*</span>}
        {field.label}
      </span>
    );

    if (field.customRender) {
      return (
        <Form.Item
          key={field.name}
          label={label}
          name={field.name}
          rules={field.rules || []}
          required={isRequired}
        >
          {field.customRender}
        </Form.Item>
      );
    }

    return (
      <Form.Item
        key={field.name}
        label={label}
        name={field.name}
        rules={field.rules || []}
        required={isRequired}
      >
        {field.type === 'radio' ? (
          <Radio.Group style={{ display: 'flex', flexDirection: 'row', gap: 24 }}>
            {field.options?.map((option) => (
              <Radio key={String(option.value)} value={option.value} style={{ margin: 0 }}>
                {option.label}
              </Radio>
            ))}
          </Radio.Group>
        ) : field.type === 'select' ? (
          <Select placeholder={field.placeholder || `请选择${field.label}`} style={{ width: '100%' }}>
            {field.options?.map((option) => (
              <Option key={String(option.value)} value={option.value}>
                {option.label}
              </Option>
            ))}
          </Select>
        ) : field.type === 'selectMultiple' ? (
          <Select
            placeholder={field.placeholder || `请选择${field.label}`}
            style={{ width: '100%' }}
            mode="multiple"
            defaultValue={[]}
          >
            {field.options?.map((option) => (
              <Option key={String(option.value)} value={option.value}>
                {option.label}
              </Option>
            ))}
          </Select>
        ) : (
          <Input placeholder={field.placeholder || `请输入${field.label}`} />
        )}
      </Form.Item>
    );
  };

  const settingFormContent = (
    <>
      <div className={styles.requiredTips}>
        <span className={styles.requiredStar}>*</span>Required
      </div>
      <Form
        form={form}
        layout="vertical"
        requiredMark={false}
        onValuesChange={handleValuesChange}
        className={styles.formRow}
      >
        <Row gutter={24}>
          {fields.map((field) => (
            <Col span={field.type === 'groupTitle' ? 24 : 12} key={field.name}>
              {renderFieldItem(field)}
            </Col>
          ))}
        </Row>
      </Form>
    </>
  );

  const footer =
    activeTab === 'setting' ? (
      <div className={styles.footer}>
        <div className={styles.footerLeft}>
          <button type="button" className={styles.btnCancel} onClick={handleCancel}>
            Cancel
          </button>
          <button
            type="button"
            className={styles.btnDelete}
            onClick={() => {
              form.resetFields();
              onDelete();
            }}
          >
            <DeleteOutlined />
            Delete Project
          </button>
        </div>
        <button type="button" className={styles.btnSave} onClick={handleOk}>
          {confirmText}
        </button>
      </div>
    ) : null;

  return (
    <Modal
      title={<div className={styles.title}>{title}</div>}
      open={visible}
      onCancel={handleCancel}
      footer={footer}
      okText=""
      cancelText=""
      width={activeTab === 'mcp' ? 1280 : 800}
      centered
      destroyOnHidden
      className={styles.projectModal}
    >
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        className={styles.settingTabs}
        destroyInactiveTabPane
        items={[
          {
            key: 'setting',
            label: 'Setting',
            children: settingFormContent,
          },
          {
            key: 'mcp',
            label: 'MCP Tools',
            children: (
              <div className={styles.mcpTabPane}>
                <MCPToolsModal embedded visible onCancel={() => undefined} allMcptool={1} />
              </div>
            ),
          },
        ]}
      />
    </Modal>
  );
};

export default ActionModal;
