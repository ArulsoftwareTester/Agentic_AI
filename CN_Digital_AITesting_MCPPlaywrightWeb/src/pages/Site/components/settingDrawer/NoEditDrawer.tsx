// NoEditDrawer.tsx
import React, { useState, useEffect } from 'react';
import type { Dispatch, SetStateAction } from 'react';
import { Drawer, Form, Row, Col, Input, Button, Flex, message } from 'antd';
import { createStyles } from 'antd-style';
import { CloseOutlined, UpOutlined, EditOutlined, SaveOutlined } from '@ant-design/icons';
import { saveAccountCreate } from '../../../../api/projectApi';


const useStyle = createStyles(({ css }) => ({
  blueLink: css`
    color: #1890ff;
    text-decoration: underline;
    cursor: pointer;
    margin-left: 10px;
  `,
}));

// 新增字段到表单值接口
interface DrawerFormValues {
  id: string,
  name: string,
  projectId: string,
  url: string,
  role: string,
  sitemap: string,
  siteMapPath?: string;
  accountName: string,
  password: string,
  libraryId: string,
}

interface SettingsDrawerProps {
  visible: boolean;
  shouldShowExtra?: boolean;
  onClose: () => void;
  onSave: (values: DrawerFormValues) => void;
  initialValues: DrawerFormValues;
  onUpload?: () => void;
  onDownload?: () => void;
}

const NoEditDrawer: React.FC<SettingsDrawerProps> = ({
  visible,
  onClose,
  initialValues,
  shouldShowExtra=true,
}) => {
  useStyle();
  const [form] = Form.useForm();
  const [isBaseOpen, setIsBaseOpen] = useState(true);
  const [isAccountOpen, setIsAccountOpen] = useState(true);
  const [uploadFileName, setUploadFileName] = useState('');
  const [isFileUploaded, setIsFileUploaded] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [loading, setLoading] = useState(false);

  const [formValues, setFormValues] = useState<DrawerFormValues>(initialValues);

  const handleFormChange = (changedValues: Partial<DrawerFormValues>, allValues: DrawerFormValues) => {
    console.log('表单值变化:', changedValues, allValues);
    setFormValues(prev => ({ ...prev, ...allValues }));
  };

  const handleCancel = () => {
    form.resetFields();
    setFormValues(initialValues);
    setUploadFileName('');
    setIsFileUploaded(false);
    setIsEditing(false);
    onClose();
  };

  const handleEdit = () => {
    setIsEditing(true);
  };

  const handleSave = async () => {
    try {
      setLoading(true);
      const values = await form.validateFields();
      const saveData = {
        id: formValues.id,
        libraryId: formValues.libraryId,
        projectId: formValues.projectId,
        name: formValues.name,
        ...values
      };
      await saveAccountCreate(saveData);
      message.success('保存成功');
      setIsEditing(false);
      // 可以调用父组件的onSave回调
      // onSave && onSave(saveData);
    } catch (error) {
      console.error('保存失败:', error);
      message.error('保存失败，请重试');
    } finally {
      setLoading(false);
    }
  };

  const togglePanel = (setIsVisible: Dispatch<SetStateAction<boolean>>) => {
    setIsVisible(prev => !prev);
  };

  useEffect(() => {
    setFormValues(initialValues);
    form.setFieldsValue(initialValues);
    setUploadFileName(initialValues.sitemap || '');
  }, [initialValues, form]);

  useEffect(() => {
    if (visible) {
      console.log('抽屉打开，设置表单值:', initialValues);
      form.resetFields();
      form.setFieldsValue(initialValues);
      setFormValues(initialValues);
      setUploadFileName(initialValues.sitemap || '');
    }
  }, [visible, initialValues, form]);

  return (
    <Drawer
      title="Case Setting"
      placement="right"
      closable={false}
      onClose={handleCancel}
      open={visible}
      width={600}
      extra={
        shouldShowExtra &&(
        <Flex gap="small" align="center">
          {!isEditing ? (
            <>
              <Button 
                type="link"
                size="small"
                icon={<EditOutlined />} 
                onClick={handleEdit} 
              >
                Edit
              </Button>
              <Button type="link" size="small" onClick={handleCancel}>
                Cancel
              </Button>
            </>
          ) : (
            <>
              <Button 
                type="primary"
                size="small"
                icon={<SaveOutlined />} 
                onClick={handleSave} 
                loading={loading}
              >
                Save
              </Button>
              <Button 
                type="link"
                size="small"
                onClick={() => {
                  setIsEditing(false);
                  form.setFieldsValue(initialValues);
                  setFormValues(initialValues);
                }} 
              >
                Cancel
              </Button>
            </>
          )}
          
          <Button
            icon={<CloseOutlined />}
            onClick={handleCancel}
            style={{
              border: 'none',
              boxShadow: 'none',
              background: 'none',
              color: 'inherit',
              fontSize: '16px',
              padding: 0,
              height: 'auto',
            }}
          />
        </Flex>
        )
      }
    >
      <Form
        form={form}
        layout="vertical"
        disabled={!isEditing}
        onValuesChange={handleFormChange}
        initialValues={initialValues}
      >
        {/* Base 折叠项 */}
        <Form.Item colon={false}>
          <div
            style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}
            onClick={() => togglePanel(setIsBaseOpen)}
          >
            <span className="fontStyle">Basic</span>
            <div className="lineStyle"></div>
            <span className="iconStyle" style={{ transform: isBaseOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.3s ease' }}>
              <UpOutlined />
            </span>
          </div>

          {isBaseOpen && (
            <>
              <Form.Item label="" name="url" style={{ marginTop: 40 }}>
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">URL</span>
                  </Col>
                  <Col span={12}>
                    <Input value={formValues.url} onChange={(e) => setFormValues(prev => ({ ...prev, url: e.target.value }))} />
                  </Col>
                </Row>
              </Form.Item>

              <Form.Item label="" name="role">
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Role</span>
                  </Col>
                  <Col span={12}>
                    <Input value={formValues.role} onChange={(e) => setFormValues(prev => ({ ...prev, role: e.target.value }))} />
                  </Col>
                </Row>
              </Form.Item>

              <Form.Item label="" name="sitemap">
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Sitemap</span>
                  </Col>
                  <Col span={16}>
                    <Row align="middle" gutter={8}>
                      <Col span={18}>
                        <Input
                          value={uploadFileName || formValues.sitemap}
                          onChange={(e) => {
                            if (!isFileUploaded) {
                              setFormValues(prev => ({ ...prev, sitemap: e.target.value }));
                            }
                          }}
                          
                        />
                      </Col>
                      <Col span={6} style={{ textAlign: 'right' }}>
                        <div style={{ display: 'flex', alignItems: 'center' }}>
                          
                        </div>
                      </Col>
                    </Row>
                  </Col>
                </Row>
              </Form.Item>
            </>
          )}
        </Form.Item>

        {/* Account 折叠项（追加新字段） */}
        <Form.Item colon={false}>
          <div
            style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}
            onClick={() => togglePanel(setIsAccountOpen)}
          >
            <span className="fontStyle">Account</span>
            <div className="lineStyle"></div>
            <span className="iconStyle" style={{ transform: isAccountOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.3s ease' }}>
              <UpOutlined />
            </span>
          </div>

          {isAccountOpen && (
            <>
              <Form.Item
                label=""
                name="accountName"
                style={{ marginTop: 40 }}
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Account Name</span>
                  </Col>
                  <Col span={12}>
                    <Input value={formValues.accountName} onChange={(e) => setFormValues(prev => ({ ...prev, accountName: e.target.value }))} />
                  </Col>
                </Row>
              </Form.Item>

              <Form.Item
                label=""
                name="password"
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Password</span>
                  </Col>
                  <Col span={12}>
                    <Input value={formValues.password} onChange={(e) => setFormValues(prev => ({ ...prev, password: e.target.value }))} />
                  </Col>
                </Row>
              </Form.Item>

            </>
          )}
        </Form.Item>
      </Form>
    </Drawer>
  );
};

export default NoEditDrawer;