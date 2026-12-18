// SettingsDrawer.tsx
import React, { useState, useEffect, forwardRef } from 'react';
import type { Dispatch, SetStateAction } from 'react';
import { Drawer, Form, Row, Col, Input, Select, Button, Flex} from 'antd';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import { createStyles } from 'antd-style';
import { CloseOutlined, UpOutlined } from '@ant-design/icons';


const { Option } = Select;

const useStyle = createStyles(({ css }) => ({
  blueLink: css`
    color: #1890ff;
    text-decoration: underline;
    cursor: pointer;
    margin-left: 10px;
  `,
}));

interface DrawerFormValues {
  name: string;
  description: string;
  role: string;
  queueSize: string;
  id: string;
  projectId: string;
  testPhase?: string ;
  isBVT?:boolean;
  /**
   * Suite 级 LoginMutex 开关（Spec P5 灰度发布）。
   * undefined/null=跟随全局配置，true=强制启用，false=强制禁用。
   */
  enableLoginMutex?: boolean | null;
  // sitemap: string;
  // siteMapPath?: string;
}

interface SettingsDrawerProps {
  visible: boolean;
  onClose: () => void;
  onSave: (values: DrawerFormValues) => void;
  initialValues: DrawerFormValues;
  onUpload?: () => void;
  onDownload?: () => void;
}

interface ControlledSelectProps {
  value?: string | boolean;
  onChange?: (value: string) => void;
  children: React.ReactNode;
  style?: React.CSSProperties;
}

const ControlledSelect = forwardRef<any, ControlledSelectProps>(
  (props, ref) => {
    const { value, onChange, children, style } = props;
    const [selectValue, setSelectValue] = useState<string | boolean | undefined>(value);
    const selectKey = value !== undefined ? `select-${value}` : 'select-null';

    useEffect(() => {
      console.log('外部值变化:', value);
      setSelectValue(value);
    }, [value]);

    const handleChange = (newValue: string) => {
      console.log('选择值变化:', newValue);
      setSelectValue(newValue);
      onChange?.(newValue);
    };

    return (
      <Select
        ref={ref}
        value={typeof selectValue === 'boolean' ? String(selectValue) : selectValue}
        onChange={handleChange}
        style={style}
        key={selectKey}
      >
        {children}
      </Select>
    );
  }
);

const SettingsDrawer: React.FC<SettingsDrawerProps> = ({
  visible,
  onClose,
  onSave,
  initialValues
}) => {
  useStyle();
  const [form] = Form.useForm();
  const [isBaseOpen, setIsBaseOpen] = useState(true);
  const [isRunQueueOpen, setIsRunQueueOpen] = useState(true);
  const [isTestPhaseOpen, setIsTestPhaseOpen] = useState(true);
  const [isLoginMutexOpen, setIsLoginMutexOpen] = useState(true);
  // const [uploadFileUrl, setUploadFileUrl] = useState('');
  // const [uploadFileName, setUploadFileName] = useState('');
  const [formValues, setFormValues] = useState<DrawerFormValues>(initialValues);

  const handleFormChange = (changedValues: Partial<DrawerFormValues>, allValues: DrawerFormValues) => {
    console.log('表单值变化:', changedValues, allValues);
    setFormValues(allValues);
  };

  const handleCancel = () => {
    form.resetFields();
    setFormValues(initialValues);
    // setUploadFileUrl('');
    // setUploadFileName('');
    onClose();
  };

  const handleSave = () => {
    console.log('保存时的formValues:', formValues); // 检查状态值
    
    // 使用formValues而不是form.getFieldsValue()
    const values = { ...formValues };
    
    // 确保ID和projectId存在
    values.id = initialValues.id || '';
    values.projectId = initialValues.projectId || '';

    // if (uploadFileUrl) {
    //   values.siteMapPath = uploadFileUrl;
    //   values.sitemap = uploadFileName;
    // }

    console.log('保存的值:', values); // 检查最终保存的值
    onSave(values);
    
    // 重置表单和状态
    form.resetFields();
    setFormValues(initialValues);
    // setUploadFileUrl('');
    // setUploadFileName('');
  };

  const togglePanel = (setIsVisible: Dispatch<SetStateAction<boolean>>) => {
    setIsVisible(prev => !prev);
  };

  useEffect(() => {
    setFormValues(initialValues);
    form.setFieldsValue(initialValues);
    // setUploadFileUrl(initialValues.siteMapPath || '');
    // setUploadFileName(initialValues.sitemap || '');
  }, [initialValues, form]);

  useEffect(() => {
    if (visible) {
      console.log('抽屉打开，设置表单值:', initialValues);
      form.resetFields();
      form.setFieldsValue(initialValues);
      setFormValues(initialValues);
      // setUploadFileUrl(initialValues.siteMapPath || '');
      // setUploadFileName(initialValues.sitemap || '');
    }
  }, [visible, initialValues, form]);

  return (
    <Drawer
      title="Setting"
      placement="right"
      closable={false}
      onClose={handleCancel}
      open={visible}
      width={600}
      extra={
        <Flex gap="small" align="center">
          <Button type="link" size="small" onClick={handleCancel}>
            Cancel
          </Button>
          <CommonButton
            onClick={handleSave}
            size="small"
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
      }
    >
      <Form
        form={form}
        layout="vertical"
        onValuesChange={handleFormChange}
        initialValues={initialValues}
      >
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
              <Form.Item label="" name="name" style={{ marginTop: 40 }}>
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Name</span>
                  </Col>
                  <Col span={12}>
                    <Input 
                      value={formValues.name} 
                      onChange={(e) => setFormValues(prev => ({ ...prev, name: e.target.value }))} 
                      autoFocus 
                    />
                  </Col>
                </Row>
              </Form.Item>

               <Form.Item label="" name="description" style={{ marginTop: 40 }}>
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">description</span>
                  </Col>
                  <Col span={12}>
                    <Input 
                      value={formValues.description} 
                      onChange={(e) => setFormValues(prev => ({ ...prev, description: e.target.value }))} 
                      autoFocus 
                    />
                  </Col>
                </Row>
              </Form.Item>
              

              {/* <Form.Item label="" name="role">
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Role</span>
                  </Col>
                  <Col span={12}>
                    <Input 
                      value={formValues.role} 
                      onChange={(e) => setFormValues(prev => ({ ...prev, role: e.target.value }))} 
                    />
                  </Col>
                </Row>
              </Form.Item> */}
            </>
          )}
        </Form.Item>

        <Form.Item colon={false}>
          <div
            style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}
            onClick={() => togglePanel(setIsRunQueueOpen)}
          >
            <span className="fontStyle">Run Queue</span>
            <div className="lineStyle"></div>
            <span className="iconStyle" style={{ transform: isRunQueueOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.3s ease' }}>
              <UpOutlined />
            </span>
          </div>

          {isRunQueueOpen && (
            <>
              <Form.Item
                label=""
                name="queueSize"
                style={{ marginTop: 40 }}
                initialValue={initialValues.queueSize || '1'}
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Maximum Queue Size</span>
                  </Col>
                  <Col span={12}>
                    <ControlledSelect
                      style={{ width: '100%' }}
                      value={formValues.queueSize}
                      onChange={(value) => setFormValues(prev => ({ ...prev, queueSize: value }))}
                    >
                      <Option value="1">1</Option>
                      <Option value="2">2</Option>
                      <Option value="3">3</Option>
                      <Option value="4">4</Option>
                      <Option value="5">5</Option>
                    </ControlledSelect>
                  </Col>
                </Row>
              </Form.Item>
            </>
          )}
        </Form.Item>

        <Form.Item colon={false}>
          <div
            style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}
            onClick={() => togglePanel(setIsTestPhaseOpen)}
          >
            <span className="fontStyle">Test Phase</span>
            <div className="lineStyle"></div>
            <span className="iconStyle" style={{ transform: isTestPhaseOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.3s ease' }}>
              <UpOutlined />
            </span>
          </div>

          {isTestPhaseOpen && (
            <>
              <Form.Item
                label=""
                name="testPhase"
                style={{ marginTop: 40 }}
                initialValue={initialValues.testPhase || 'Unit Testing'}
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Test Phase</span>
                  </Col>
                  <Col span={12}>
                    <ControlledSelect
                      style={{ width: '100%' }}
                      value={formValues.testPhase}
                      onChange={(value) => setFormValues(prev => ({ ...prev, testPhase: value }))}
                    >
                      <Option value="Unit Testing">Unit Testing</Option>
                      <Option value="Integration Testing">Integration Testing</Option>
                      <Option value="System Testing">System Testing</Option>
                      <Option value="Acceptance Testing">Acceptance Testing</Option>
                    </ControlledSelect>
                  </Col>
                </Row>
              </Form.Item>

              <Form.Item
                label=""
                name="isBVT"
                initialValue={initialValues.isBVT !== undefined ? initialValues.isBVT : true}
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">BVT</span>
                  </Col>
                  <Col span={12}>
                    <ControlledSelect
                      style={{ width: '100%' }}
                      value={formValues.isBVT}
                      onChange={(value) => setFormValues(prev => ({ ...prev, isBVT: value === 'true' ? true : false }))}
                    >
                      <Option value="true">Yes</Option>
                      <Option value="false">No</Option>
                    </ControlledSelect>
                  </Col>
                </Row>
              </Form.Item>
            </>
          )}
        </Form.Item>

        <Form.Item colon={false}>
          <div
            style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}
            onClick={() => togglePanel(setIsLoginMutexOpen)}
          >
            <span className="fontStyle">Login Mutex</span>
            <div className="lineStyle"></div>
            <span className="iconStyle" style={{ transform: isLoginMutexOpen ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.3s ease' }}>
              <UpOutlined />
            </span>
          </div>

          {isLoginMutexOpen && (
            <>
              <Form.Item
                label=""
                name="enableLoginMutex"
                style={{ marginTop: 40 }}
                initialValue={
                  initialValues.enableLoginMutex === null || initialValues.enableLoginMutex === undefined
                    ? 'inherit'
                    : String(initialValues.enableLoginMutex)
                }
              >
                <Row align="middle" gutter={8}>
                  <Col span={4}>
                    <span className="nameLable">Mode</span>
                  </Col>
                  <Col span={12}>
                    <ControlledSelect
                      style={{ width: '100%' }}
                      value={
                        formValues.enableLoginMutex === null || formValues.enableLoginMutex === undefined
                          ? 'inherit'
                          : String(formValues.enableLoginMutex)
                      }
                      onChange={(value) => {
                        const mapped: boolean | null =
                          value === 'true' ? true :
                          value === 'false' ? false :
                          null; // 'inherit' → null（跟随全局）
                        setFormValues(prev => ({ ...prev, enableLoginMutex: mapped }));
                      }}
                    >
                      <Option value="inherit">Inherit Global (Default)</Option>
                      <Option value="true">Force Enabled (Gray Release)</Option>
                      <Option value="false">Force Disabled (Rollback)</Option>
                    </ControlledSelect>
                  </Col>
                </Row>
              </Form.Item>
              <Row style={{ marginTop: 8, marginLeft: 4 }}>
                <Col span={20}>
                  <span style={{ color: '#888', fontSize: 12 }}>
                    Controls whether test cases with the same login account run sequentially.
                    Use "Inherit Global" to follow global config, "Force Enabled" for gray release on this suite,
                    or "Force Disabled" for emergency rollback on this suite.
                  </span>
                </Col>
              </Row>
            </>
          )}
        </Form.Item>
      </Form>
    </Drawer>
  );
};

export default SettingsDrawer;