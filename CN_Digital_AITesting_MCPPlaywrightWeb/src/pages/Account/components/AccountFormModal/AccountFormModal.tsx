import React, { useState, useEffect } from 'react';
import { Drawer, Form, Input, Switch, Button, message } from 'antd';
import { GetFormJsonAgentAccountSecret, SaveFormJsonAgentAccountSecret } from '@/api/projectApi';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import styles from './AccountFormModal.module.less';

const { TextArea } = Input;

interface Account {
  id: string;
  accountName: string;
  roleId: string;
  description: string;
  homePageURL: string;
  isDefault: boolean;
  environmentId: string;
  secret: string;
  extensionSecret: string;
}


interface AccountFormDrawerProps {
  open: boolean;
  onClose: () => void;
  onSuccess: () => void;
  editingAccount?: Account | null;
  environmentId?: string;
}

const AccountFormDrawer: React.FC<AccountFormDrawerProps> = ({
  open,
  onClose,
  onSuccess,
  editingAccount,
  environmentId,
}) => {
  const [form] = Form.useForm();
  const [loading, setLoading] = useState(false);
  const [submitLoading, setSubmitLoading] = useState(false);

  // 当抽屉打开时，如果是编辑模式，获取账号详情
  useEffect(() => {
    if (open && editingAccount?.id) {
      fetchAccountDetail(editingAccount.id);
    } else if (open) {
      // 新增模式，重置表单
      form.resetFields();
      form.setFieldsValue({
        isDefault: false,
      });
    }
  }, [open, editingAccount, form]);

  // 获取账号详情
  const fetchAccountDetail = async (id: string) => {
    setLoading(true);
    try {
      const response = await GetFormJsonAgentAccountSecret({ id });
      if (response.data && response.data.Tag === 1) {
        const accountData = response.data.Data;
        form.setFieldsValue({
          accountName: accountData.AccountName,
          password: accountData.Secret, // 使用 secret 字段作为 password
          extensionSecret: accountData.ExtensionSecret,
          roleId: accountData.RoleId,
          description: accountData.Description,
          homePageURL: accountData.HomePageURL,
          isDefault: accountData.IsDefault,
        });
      } else {
        message.error(response.data?.Message || '获取账号详情失败');
      }
    } catch (error) {
      console.error('获取账号详情失败:', error);
      message.error('获取账号详情失败，请重试');
    } finally {
      setLoading(false);
    }
  };

  // 提交表单
  const handleSubmit = async () => {
    try {
      const values = await form.validateFields();
      setSubmitLoading(true);

      const { password, ...otherValues } = values;
      const params = {
        ...otherValues,
        secret: password, // 将 password 字段映射为 secret
        environmentId: environmentId,
        id: editingAccount?.id || undefined,
      };

      const response = await SaveFormJsonAgentAccountSecret(params);

      if (response.data && response.data.Tag === 1) {
        message.success(editingAccount ? '更新成功' : '添加成功');
        onSuccess();
        handleClose();
      } else {
        message.error(response.data?.Message || '保存失败');
      }
    } catch (error) {
      console.error('保存失败:', error);
      message.error('保存失败，请重试');
    } finally {
      setSubmitLoading(false);
    }
  };

  // 关闭操作
  const handleClose = () => {
    form.resetFields();
    onClose();
  };

  return (
    <Drawer
      title="Account"
      open={open}
      onClose={handleClose}
      width={600}
      className={styles.accountFormDrawer}
    >
      <Form
        form={form}
        layout="vertical"
        className={styles.form}
        disabled={loading}
      >
        <div className={styles.requiredNote}>
          <span style={{ color: '#ff4d4f' }}>*</span>Required
        </div>

        <Form.Item
          label={
            <span>
              Account Name
            </span>
          }
          name="accountName"
          rules={[{ required: true, message: 'Please input account name' }]}
        >
          <Input placeholder="Please input account name,e.g.xxx@xxx.com" />
        </Form.Item>

        <Form.Item
          label={
            <span>
              Password
            </span>
          }
          name="password"
          rules={[{ required: true, message: 'Please input password' }]}
        >
          <Input placeholder="Please input password" />
        </Form.Item>

        <Form.Item
          label="Extension Secret"
          name="extensionSecret"
        >
          <TextArea
            placeholder="Please input extension secret"
            rows={4}
            defaultValue=""
          />
        </Form.Item>

        <Form.Item
          label={
            <span>
              Role
            </span>
          }
          name="roleId"
          rules={[{ required: true, message: 'Please input role' }]}
        >
          <Input placeholder="Please input role, e.g PM" />
        </Form.Item>

        <Form.Item
          label={
            <span>
              Description
            </span>
          }
          name="description"
          rules={[{ required: true, message: 'Please input description' }]}
        >
          <TextArea
            placeholder="Please input description"
            rows={4}
          />
        </Form.Item>

        <Form.Item
          label={
            <span>
              home Page URL 
            </span>
          }
          name="homePageURL"
        >
          <Input placeholder="Please input home Page URL " />
        </Form.Item>

        <Form.Item
          label={
            <span>
              Is Default
            </span>
          }
          name="isDefault"
          valuePropName="checked"
        >
          <div className={styles.switchContainer}>
            <Switch />
            <span className={styles.switchLabel}>As default account</span>
          </div>
        </Form.Item>

        <div className={styles.footer}>
          <Button onClick={handleClose} className={styles.cancelBtn}>
            Cancel
          </Button>
          <CommonButton
            onClick={handleSubmit}
            loading={submitLoading}
            className={styles.saveBtn}
          >
            Save
          </CommonButton>
        </div>
      </Form>
    </Drawer>
  );
};

export default AccountFormDrawer;
