import React, {  useEffect } from 'react';
import { Modal, Form, Select, message } from 'antd';
import styles from './ActionModal.module.less';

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
    console.log('select changed:', v);
    onChange?.(v);
  };

  return (
    <Modal
      title={title}
      open={visible}
      onOk={handleOk}
      onCancel={onCancel}
      okText={confirmText}
      cancelText="取消"
      width={400}
      className={styles.actionModal}
    >
      <Form form={form} layout="vertical">
        <Form.Item
          label={label}
          name="category"
          rules={[{ required: true, message: '请选择一个选项' }]}
        >
          <Select
            placeholder="请选择"
            options={options}
            onChange={handleSelectChange}
            allowClear
            className={styles.selectField}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
};

export default ActionModal;