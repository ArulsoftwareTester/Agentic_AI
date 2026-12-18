import React, {  useEffect } from 'react';
import { Modal, Form, Select, message } from 'antd';

interface ActionModalProps {
  title: string;
  label: string;
  visible: boolean;
  onOk: (value: string) => void;
  onCancel: () => void;
  confirmText: string;
  options: { value: string; label: string }[];
  value?: string | null; // 用于控制 select 的值
  onChange?: (value: string) => void; // 接收 select 的变化
}

const ActionModal: React.FC<ActionModalProps> = ({
  title,
  label,
  visible,
  onOk,
  onCancel,
  confirmText,
  options,
  value,
  onChange
}) => {
  const [form] = Form.useForm();

  // 同步 value 到表单字段
  useEffect(() => {
    console.log('value changed======', value);
    form.setFieldsValue({ category: null });
    if (value !== undefined && value !== null) {
      form.setFieldsValue({ category: value });
    }
  }, [value, form]);

  const handleOk = () => {
  form.validateFields().then((values) => {
    if (!values.category) {
      message.warning('请选择一个选项');
      return;
    }
    onOk(values.category);
  }).catch((errorInfo) => {
    console.log('Validation failed:', errorInfo);
  });
};

  const handleSelectChange = (v: string) => {
    form.setFieldsValue({ category: v });
    if (onChange) {
      onChange(v); // 通知父组件更新 value
    }
  };

  return (
    <Modal
      title={<div style={{ fontSize: '20px', fontWeight: 'bold' }}>{title}</div>}
      open={visible}
      onOk={handleOk}
      onCancel={() => {
        onCancel();
        // 可以在这里清空或者让父组件处理
      }}
      okButtonProps={{
        style: {
          background: 'var(--oneforma-gradient)',
          boxShadow: '0px 4px 10px 0px rgba(0, 0, 0, 0.2)',
          border: 'none',
        },
      }}
      okText={confirmText}
      cancelText="Cancel"
    >
      <Form form={form} layout="vertical" requiredMark={true}>
        <Form.Item
          label={label}
          name="category"
          rules={[{ required: true, message: 'Please select a category!' }]}
        >
          <Select
            value={value || undefined} // 受控 value
            onChange={handleSelectChange}
            style={{ width: '100%' }}
            placeholder="Please select"
            showSearch
            optionFilterProp="children"
            filterOption={(input, option) =>
              (option?.props.children as string).toLowerCase().includes(input.toLowerCase())
            }
          >
            {options.map((option) => (
              <Select.Option key={option.value} value={option.value}>
                {option.label}
              </Select.Option>
            ))}
          </Select>
        </Form.Item>
      </Form>
    </Modal>
  );
};

export default ActionModal;