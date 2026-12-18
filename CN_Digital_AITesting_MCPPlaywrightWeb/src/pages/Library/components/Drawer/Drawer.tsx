// SettingsDrawer.tsx
import React, { useState, useEffect } from 'react';
import type { Dispatch, SetStateAction } from 'react';
import { Drawer, Form, Row, Col, Input, Button, Flex, message, Upload } from 'antd';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import type { RcFile, UploadProps } from 'antd/es/upload';
import { createStyles } from 'antd-style';
import { CloseOutlined, UpOutlined } from '@ant-design/icons';
import { downloadFile } from '@/api/projectApi';
import styles from './Drawer.module.less';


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

// 定义ControlledSelect组件
// interface ControlledSelectProps {
//   value?: string;
//   onChange?: (value: string) => void;
//   children: React.ReactNode;
//   style?: React.CSSProperties;
// }

// const ControlledSelect = forwardRef<any, ControlledSelectProps>(
//   (props, ref) => {
//     const { value, onChange, children, style } = props;
//     const [selectValue, setSelectValue] = useState<string | undefined>(value);

//     useEffect(() => {
//       setSelectValue(value);
//     }, [value]);

//     const handleChange = (newValue: string) => {
//       setSelectValue(newValue);
//       onChange?.(newValue);
//     };

//     return (
//       <Select
//         ref={ref}
//         value={selectValue}
//         onChange={handleChange}
//         style={style}
//       >
//         {children}
//       </Select>
//     );
//   }
// );

const SettingsDrawer: React.FC<SettingsDrawerProps> = ({
  visible,
  onClose,
  onSave,
  initialValues,
  onUpload,
  onDownload,
  shouldShowExtra=true,
}) => {
  useStyle();
  const [form] = Form.useForm();
  const [isBaseOpen, setIsBaseOpen] = useState(true);
  const [isAccountOpen, setIsAccountOpen] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [uploadFileUrl, setUploadFileUrl] = useState('');
  const [uploadFileName, setUploadFileName] = useState('');
  const [isFileUploaded, setIsFileUploaded] = useState(false);

  const [formValues, setFormValues] = useState<DrawerFormValues>(initialValues);

  const handleFormChange = (changedValues: Partial<DrawerFormValues>, allValues: DrawerFormValues) => {
    console.log('表单值变化:', changedValues, allValues);
    setFormValues(allValues);
  };

  const handleCancel = () => {
    form.resetFields();
    setFormValues(initialValues);
    setUploadFileUrl('');
    setUploadFileName('');
    setIsFileUploaded(false);
    onClose();
  };

  const handleSave = () => {
    const values = form.getFieldsValue() as DrawerFormValues;
    values.id = initialValues.id || '';
    values.projectId = initialValues.projectId || '';

    if (uploadFileUrl) {
      values.siteMapPath = uploadFileUrl;
      values.sitemap = uploadFileName;
    }

    onSave(values);
    form.resetFields();
    setUploadFileUrl('');
    setUploadFileName('');
    setIsFileUploaded(false);
  };

  const togglePanel = (setIsVisible: Dispatch<SetStateAction<boolean>>) => {
    setIsVisible(prev => !prev);
  };

  const customRequest: UploadProps['customRequest'] = async (options) => {
    const { file, onSuccess, onError } = options;
    setUploading(true);
    const formData = new FormData();
    formData.append('file', file as RcFile);

    try {
      const response = await fetch('/api/File/UploadFileTxt', {
        method: 'POST',
        body: formData,
      });

      if (response.ok) {
        const data = await response.json();
        if (data.Tag === 1) {
          setUploadFileUrl(data.Data);
          let fileName = (file as RcFile).name;
          if (fileName.includes('/') || fileName.includes('\\')) {
            fileName = fileName.split(/[\\/]/).pop() || (file as RcFile).name;
          }
          setUploadFileName(fileName);
          form.setFieldsValue({ sitemap: fileName, siteMapPath: data.Data });
          setIsFileUploaded(true);
          onSuccess?.(null, file as RcFile);
          message.success('文件上传成功');
          onUpload?.();
        } else {
          onError?.(new Error(data.message || '上传失败'), file as RcFile);
          message.error('文件上传失败: ' + data.message);
        }
      } else {
        onError?.(new Error('上传失败，状态码: ' + response.status), file as RcFile);
        message.error('文件上传失败，状态码: ' + response.status);
      }
    } catch (error) {
      console.error('上传错误:', error);
      onError?.(error as Error, file as RcFile);
      message.error('文件上传失败: ' + (error as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const beforeUpload = (file: RcFile) => {
    const isLt100M = file.size / 1024 / 1024 < 100;
    if (!isLt100M) {
      message.error('文件大小不能超过100MB');
      return Upload.LIST_IGNORE;
    }
    return true;
  };

  const handleDownload = async () => {
    if (!uploadFileUrl) {
      message.error('没有可下载的文件');
      return;
    }

    setDownloading(true);
    try {
      const response = await downloadFile({ filePath: uploadFileUrl });
      const blob = response.data;

      // 1. 从响应头提取文件名（可能不带后缀）
      let filename = 'downloaded';
      const disposition = response.headers['content-disposition'];
      if (disposition) {
        const match = disposition.match(/filename="([^"]+)"/);
        if (match && match[1]) {
          filename = match[1];
        }
      }

      // 2. 从上传的文件名中提取后缀
      let uploadExt = '';
      if (uploadFileName) {
        const nameParts = uploadFileName.split('.');
        if (nameParts.length > 1) {
          uploadExt = `.${nameParts.pop()!}`;
        }
      }

      // 3. 修复下载文件名
      if (uploadExt && !filename.includes('.')) {
        filename += uploadExt;
      }

      // 4. 触发浏览器下载
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);

      message.success('文件下载成功');
      onDownload?.();
    } catch (error) {
      console.error('下载错误:', error);
      message.error('文件下载失败: ' + (error as Error).message);
    } finally {
      setDownloading(false);
    }
  };

  useEffect(() => {
    setFormValues(initialValues);
    form.setFieldsValue(initialValues);
    setUploadFileUrl(initialValues.siteMapPath || '');
    setUploadFileName(initialValues.sitemap || '');
  }, [initialValues, form]);

  useEffect(() => {
    if (visible) {
      console.log('抽屉打开，设置表单值:', initialValues);
      form.resetFields();
      form.setFieldsValue(initialValues);
      setFormValues(initialValues);
      setUploadFileUrl(initialValues.siteMapPath || '');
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
      className={styles.settingsDrawer}
      extra={
        shouldShowExtra &&(
        <Flex gap="small" align="center">
          <Button onClick={handleCancel} shape="round">
            Cancel
          </Button>
          
          <CommonButton
            onClick={handleSave}
            shape="round"
            style={{
              padding: '0 24px',
              height: '32px'
            }}
          >
            Save
          </CommonButton>
         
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
        // disabled={true}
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
              {/* <Form.Item
                label=""
                name="name"
                style={{ marginTop: 40 }}
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Name</span>
                  </Col>
                  <Col span={12}>
                    <Input value={formValues.name} onChange={(e) => setFormValues(prev => ({ ...prev, name: e.target.value }))} autoFocus />
                  </Col>
                </Row>
              </Form.Item> */}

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
                          <Upload
                            customRequest={customRequest}
                            beforeUpload={beforeUpload}
                            showUploadList={false}
                          >
                            <Button
                              type="text"
                              loading={uploading}
                              style={{ padding: 0, color: '#1890ff', marginRight: 8 }}
                              
                            >
                              Upload
                            </Button>
                          </Upload>
                          <Button
                            type="text"
                            onClick={handleDownload}
                            loading={downloading}
                            style={{ padding: 0, color: '#1890ff' }}
                            
                          >
                            Download
                          </Button>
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

export default SettingsDrawer;