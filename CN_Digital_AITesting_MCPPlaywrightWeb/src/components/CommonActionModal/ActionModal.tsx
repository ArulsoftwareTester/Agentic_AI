import React, { useEffect, useState } from 'react';
import { Modal, Form, Input, Select, Radio, Button } from 'antd';
import type { FieldConfig } from '@/types/field';
import { CommonButton } from '../CommonButton/CommonButton';

const { Option } = Select;


interface ActionModalProps {
  title: string;
  visible: boolean;
  onOk: (values: any) => Promise<void> | void;
  onCancel: () => void;
  confirmText: string;
  fields: FieldConfig[];
  values?: Record<string, any>;
  onChange?: (values: Record<string, any>) => void;
}

const ActionModal: React.FC<ActionModalProps> = ({
  title,
  visible,
  onOk,
  onCancel,
  confirmText,
  fields = [],
  values,
  onChange
}) => {
  const [form] = Form.useForm();
  const [confirmLoading, setConfirmLoading] = useState(false);

  useEffect(() => {
    if (visible) {
      form.setFieldsValue(values || {});
    }
  }, [visible, values, form]);

  const handleOk = () => {
    form.validateFields().then(async formValues => {
      // P-Fix-ConfirmDisable: prevent double-click on Confirm button.
      // Set loading before async onOk, reset after completion.
      setConfirmLoading(true);
      try {
        await onOk(formValues);
        form.resetFields();
        if (onChange) onChange({});
      } catch (error) {
        console.error('ActionModal onOk error:', error);
      } finally {
        setConfirmLoading(false);
      }
    }).catch(error => {
      console.error('表单校验失败:', error);
    });
  };

  const handleValuesChange = (_: any, allValues: Record<string, any>) => {
    console.log('allValues:', allValues);
    if (onChange) {
      onChange(allValues);
    }
  };

  const footer = (
    <div style={{
      display: 'flex',
      justifyContent: 'flex-end',
      gap: '12px',
      width: '100%',
      padding: '0 0 10px'
    }}>
      <div style={{ flex: 1, textAlign: 'left' }}>
        <Button
          style={{
            borderRadius: '20px',
            height: '40px',
            padding: '0 24px',
            fontSize: '16px',
            fontWeight: 500
          }}
          onClick={() => {
            form.resetFields();
            onCancel();
          }}
        >
          Cancel
        </Button>
      </div>
      <div style={{ flex: '1', textAlign: 'right' }}>
        <CommonButton
          style={{
            borderRadius: '20px',
            height: '40px',
            padding: '0 24px',
            fontSize: '16px',
            fontWeight: 500,
            border: 'none',
            boxShadow: '0 4px 10px rgba(0, 0, 0, 0.15)'
          }}
          onClick={handleOk}
          loading={confirmLoading}
          disabled={confirmLoading}
        >
          {confirmText}
        </CommonButton>
      </div>
    </div>
  );

  return (
    <Modal
      title={<div style={{ fontSize: '20px', fontWeight: 'bold' }}>{title}</div>}
      open={visible}
      onOk={handleOk}
      onCancel={() => {
        form.resetFields();
        onCancel();
      }}
      footer={footer}
      okText=""
      cancelText=""
    >
      <Form 
        form={form} 
        layout="vertical" 
        requiredMark="optional"
        onValuesChange={handleValuesChange}
      >
        {fields.map(field => {
          const isRequired = field.rules?.some(rule => rule.required);
          
          return (
            <Form.Item
              key={field.name}
              label={
                <span style={{ fontWeight: 'bold' }}>
                  {isRequired && <span style={{ color: '#f5222d', marginRight: '4px' }}>*</span>}
                  {field.label}
                </span>
              }
              name={field.name}
              rules={field.rules || []}
              required={isRequired}
            >
              {field.customRender ? (
                field.customRender
              ) : field.type === 'radio' ? (
                <Radio.Group
                  style={{ display: 'flex', flexDirection: 'row', gap: '20px' }}
                >
                  {field.options?.map(option => (
                    <Radio
                      key={option.value}
                      value={option.value}
                      style={{ margin: 0 }}
                    >
                      {option.label}
                    </Radio>
                  ))}
                </Radio.Group>
              ) : field.type === 'select' ? (
                <Select
                  placeholder={field.placeholder || `请选择${field.label}`}
                  style={{ width: '100%' }}
                >
                  {field.options?.map(option => (
                    <Option key={option.value} value={option.value}>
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
                  {field.options?.map(option => (
                    <Option key={option.value} value={option.value}>
                      {option.label}
                    </Option>
                  ))}
                </Select>
              ) : (
                <Input
                  placeholder={field.placeholder || `请输入${field.label}`}
                />
              )}
            </Form.Item>
          );
        })}
      </Form>
    </Modal>
  );
};

export default ActionModal;