// CreateTestCaseDrawer.tsx
// TestSuite / Site / McpTestSuite 共用的"创建用例抽屉"（TestSuite 版为基座，含 Platform 字段与占位符联动）
import React, { useState, useEffect } from 'react';
import {
    Drawer,
    Form,
    Input,
    Select,
    Button,
    Space,
    Typography,
    Tag,
    message,
    Row,
    Col
} from 'antd';
import { CloseOutlined } from '@ant-design/icons';
import { GetTestCaseModuleList } from '@/api/projectApi';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import { TEST_PLATFORM, platformOptions } from '@/constants';

const { Title } = Typography;
const { TextArea } = Input;
const { Option } = Select;

// 选项数据
const priorityOptions = [
    { label: '高', value: '1', color: '#FF4D4F' },
    { label: '中', value: '2', color: '#FAAD14' },
    { label: '低', value: '3', color: '#52C41A' },
];

const tagOptions = [
    { label: 'Unit Testing', value: 'Unit Testing', color: '#5ED895' },
    { label: 'Integration Testing', value: 'Integration Testing', color: '#F7CD5A' },
    { label: 'System Testing', value: 'System Testing', color: '#B5D15F' },
    { label: 'Acceptance Testing', value: 'Acceptance Testing', color: '#5CC4ED' },
];

// 根据平台获取 Test Steps 占位符
const getStepsPlaceholder = (platform: number): string => {
    switch (platform) {
        case TEST_PLATFORM.ANDROID_NATIVE:
        case TEST_PLATFORM.IOS_NATIVE:
            return 'tap "login"\nscroll down\ninput "username" into "username_field"';
        case TEST_PLATFORM.ANDROID_HYBRID:
        case TEST_PLATFORM.IOS_HYBRID:
            return 'switch to webview\ntap "login"\nswitch to native';
        case TEST_PLATFORM.WEB:
        default:
            return '1. 成功跳转certific.com\n2. 截图保存到C:\\wx\\workspace\\playwrightMCP';
    }
};

// 根据平台获取 Expected Results 占位符
const getExpectedPlaceholder = (platform: number): string => {
    switch (platform) {
        case TEST_PLATFORM.ANDROID_NATIVE:
        case TEST_PLATFORM.IOS_NATIVE:
            return 'element "success-toast" is displayed\nactivity changed to .Home';
        case TEST_PLATFORM.ANDROID_HYBRID:
        case TEST_PLATFORM.IOS_HYBRID:
            return 'webview loaded\nelement "success-toast" is displayed';
        case TEST_PLATFORM.WEB:
        default:
            return '1. 打开chrome浏览器\n2. 搜索网页https://www.google.com\n3. 进入google后搜索Certific并回车';
    }
};

// 自定义标签渲染组件
const TagSelect: React.FC<{
    value?: string[];
    onChange?: (value: string[]) => void;
    options: typeof tagOptions;
}> = ({ value = [], onChange, options }) => {
    const [selectedTags, setSelectedTags] = useState<string[]>(value);

    useEffect(() => {
        setSelectedTags(value);
    }, [value]);

    const handleSelect = (tagValue: string) => {
        if (!selectedTags.includes(tagValue)) {
            const newTags = [...selectedTags, tagValue];
            setSelectedTags(newTags);
            onChange?.(newTags);
        }
    };

    const handleDeselect = (tagValue: string) => {
        const newTags = selectedTags.filter(tag => tag !== tagValue);
        setSelectedTags(newTags);
        onChange?.(newTags);
    };

    return (
        <Select
            mode="multiple"
            placeholder="Select tags"
            value={selectedTags}
            onSelect={handleSelect}
            onDeselect={handleDeselect}
            style={{ width: '100%' }}
            optionLabelProp="label"
            tagRender={({ label, value: tagValue, closable, onClose }) => {
                const option = options.find(opt => opt.value === tagValue);
                return (
                    <Tag
                        color={option?.color}
                        closable={closable}
                        onClose={onClose}
                        style={{ marginRight: 3 }}
                    >
                        {label}
                    </Tag>
                );
            }}
        >
            {options.map(option => (
                <Option key={option.value} value={option.value} label={option.label}>
                    <Space>
                        <span style={{
                            display: 'inline-block',
                            width: 8,
                            height: 8,
                            borderRadius: '50%',
                            backgroundColor: option.color,
                            marginRight: 8
                        }} />
                        {option.label}
                    </Space>
                </Option>
            ))}
        </Select>
    );
};

// Props 类型 - 同时支持 visible 和 open
interface CreateTestCaseDrawerProps {
    visible?: boolean;
    open?: boolean;
    onClose: () => void;
    onSubmit: (values: any) => void;
    /** 默认平台（预留：继承项目配置时传入，不传则默认 Web=0） */
    defaultPlatform?: number;
}

const CreateTestCaseDrawer: React.FC<CreateTestCaseDrawerProps> = ({
    visible,
    open,
    onClose,
    onSubmit,
    defaultPlatform,
}) => {
    const [form] = Form.useForm();
    const [modules, setModules] = useState<string[]>([]);
    const [moduleLoading, setModuleLoading] = useState(false);
    // 监听平台选择，用于动态切换 Test Steps / Expected Results 占位符
    const platform = Form.useWatch<number>('platform', form) ?? TEST_PLATFORM.WEB;

    // 判断是否显示 - 兼容两种版本
    const isOpen = visible !== undefined ? visible : open;

    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 获取 Module 列表
    useEffect(() => {
        const fetchModules = async () => {
            setModuleLoading(true);
            try {
                const res = await GetTestCaseModuleList({ projectId: getSelectedProject() });
                console.log('Module API response:', res);
                if (res?.data?.Tag === 1 && Array.isArray(res.data.Data)) {
                    setModules(res.data.Data);
                } else {
                    console.warn('Failed to get modules or data format incorrect');
                    setModules([]);
                }
            } catch (error) {
                console.error('Failed to fetch modules:', error);
                setModules([]);
            } finally {
                setModuleLoading(false);
            }
        };

        if (isOpen) {
            fetchModules();
        }
    }, [isOpen]);

    // 重置表单 - 每次打开抽屉时清空所有字段
    useEffect(() => {
        if (isOpen) {
            // 打开时重置表单为空
            form.resetFields();
        }
    }, [isOpen, form]);

    const handleSubmit = () => {
        form.validateFields()
            .then(values => {
                console.log('Form values before submit:', values);
                onSubmit(values);
            })
            .catch(error => {
                console.error('表单验证失败:', error);
                message.error('请填写所有必填字段');
            });
    };

    // Drawer props
    const drawerProps: any = {
        title: null,
        placement: "right",
        width: 880,
        onClose: onClose,
        closable: false,
        bodyStyle: { padding: 0 }
    };

    if (visible !== undefined) {
        drawerProps.visible = visible;
    } else {
        drawerProps.open = open;
    }

    // 定义label样式
    const labelStyle = {
        fontFamily: '思源黑体',
        fontSize: '14px',
        fontWeight: 'bold' as const,
        marginBottom: '4px'
    };

    return (
        <Drawer {...drawerProps}>
            {/* 自定义头部 */}
            <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '16px 24px',
                borderBottom: '1px solid #f0f0f0',
            }}>
                <Title level={5} style={{
                    margin: 0,
                    color: '#2F3133',
                    fontWeight: 'bold',
                    fontSize: '16px',
                    fontFamily: '思源黑体'
                }}>
                    Create New Test Case
                </Title>
                <Space>
                    <Button onClick={onClose} style={{ borderRadius: '13px', width: '75px' }}>Cancel</Button>
                    <CommonButton
                        onClick={handleSubmit}
                        loading={moduleLoading}
                        style={{ width: '85px' }}
                    >
                        Save
                    </CommonButton>
                    <Button
                        type="text"
                        icon={<CloseOutlined />}
                        onClick={onClose}
                        style={{ marginLeft: 8 }}
                    />
                </Space>
            </div>

            <div style={{ padding: '24px' }}>
                <Form
                    form={form}
                    layout="vertical"
                    initialValues={{
                        priority: '', // 默认不选中任何优先级
                        testCaseTag: [], // 默认空数组
                        platform: defaultPlatform ?? TEST_PLATFORM.WEB, // 默认 Web 平台
                    }}
                >
                    {/* 第一行 */}
                    <Row gutter={16}>
                        <Col span={6}>
                            <Form.Item
                                name="testCaseId"
                                label={<span style={labelStyle}>Test Case ID</span>}
                                rules={[{ required: true, message: 'Please input Test Case ID' }]}
                            >
                                <Input placeholder="TC-191" />
                            </Form.Item>
                        </Col>
                        <Col span={6}>
                            <Form.Item
                                name="testCaseName"
                                label={<span style={labelStyle}>Test Case Name</span>}
                                rules={[{ required: true, message: 'Please input Test Case Name' }]}
                            >
                                <Input placeholder="Please input Test Case Name" />
                            </Form.Item>
                        </Col>
                        <Col span={6}>
                            <Form.Item
                                name="platform"
                                label={<span style={labelStyle}>Platform</span>}
                                rules={[{ required: true, message: 'Please select Platform' }]}
                            >
                                <Select placeholder="Please select">
                                    {platformOptions.map(option => (
                                        <Option key={option.value} value={option.value}>
                                            {option.label}
                                        </Option>
                                    ))}
                                </Select>
                            </Form.Item>
                        </Col>
                        <Col span={6}>
                            <Form.Item
                                name="module"
                                label={<span style={labelStyle}>Module</span>}
                                rules={[{ required: true, message: 'Please select Module' }]}
                            >
                                <Select
                                    placeholder="Please select"
                                    loading={moduleLoading}
                                    notFoundContent={moduleLoading ? "Loading..." : "No modules found"}
                                >
                                    {modules.map((mod, index) => (
                                        <Option key={String(index)} value={mod}>
                                            {mod}
                                        </Option>
                                    ))}
                                </Select>
                            </Form.Item>
                        </Col>
                    </Row>

                    {/* 第二行 */}
                    <Row gutter={16}>
                        <Col span={8}>
                            <Form.Item
                                name="role"
                                label={<span style={labelStyle}>Role</span>}
                                rules={[{ required: true, message: 'Please input Role' }]}
                            >
                                <Input placeholder="Please input Role" />
                            </Form.Item>
                        </Col>
                        <Col span={8}>
                            <Form.Item
                                name="priority"
                                label={<span style={labelStyle}>Priority</span>}
                                rules={[{ required: true, message: 'Please select Priority' }]}
                            >
                                <Select placeholder="Please select">
                                    {priorityOptions.map(option => (
                                        <Option key={option.value} value={option.value}>
                                            <Space>
                                                <span style={{
                                                    display: 'inline-block',
                                                    width: 8,
                                                    height: 8,
                                                    borderRadius: '50%',
                                                    backgroundColor: option.color,
                                                    marginRight: 8
                                                }} />
                                                {option.label}
                                            </Space>
                                        </Option>
                                    ))}
                                </Select>
                            </Form.Item>
                        </Col>
                        <Col span={8}>
                            <Form.Item
                                name="testCaseTag"
                                label={<span style={labelStyle}>Test Case Tag</span>}
                            >
                                <TagSelect options={tagOptions} />
                            </Form.Item>
                        </Col>
                    </Row>
                    {/* 新增第四行 - Precondition 字段 */}
                    <Row gutter={16}>
                        <Col span={24}>
                            <Form.Item
                                name="precondition"
                                label={<span style={labelStyle}>Precondition</span>}
                                rules={[{ required: true, message: 'Please input Precondition' }]}
                            >
                                <TextArea
                                    rows={4}
                                    placeholder="系统处于正常运行状态，存在已注册用户"
                                    style={{ resize: 'vertical', minHeight: '80px' }}
                                />
                            </Form.Item>
                        </Col>
                    </Row>


                    {/* 第三行 - Test Steps 高度增加 */}
                    <Row gutter={16}>
                        <Col span={24}>
                            <Form.Item
                                name="testSteps"
                                label={<span style={labelStyle}>Test Steps</span>}
                                rules={[{ required: true, message: 'Please input Test Steps' }]}
                            >
                                <TextArea
                                    rows={6}
                                    placeholder={getStepsPlaceholder(platform)}
                                    style={{ resize: 'vertical', minHeight: '120px' }}
                                />
                            </Form.Item>
                        </Col>
                    </Row>


                    {/* 第五行 - Expected Results 高度增加 */}
                    <Row gutter={16}>
                        <Col span={24}>
                            <Form.Item
                                name="expectedResults"
                                label={<span style={labelStyle}>Expected Results</span>}
                                rules={[{ required: true, message: 'Please input Expected Results' }]}
                            >
                                <TextArea
                                    rows={6}
                                    placeholder={getExpectedPlaceholder(platform)}
                                    style={{ resize: 'vertical', minHeight: '120px' }}
                                />
                            </Form.Item>
                        </Col>
                    </Row>
                </Form>
            </div>
        </Drawer>
    );
};

export default CreateTestCaseDrawer;
