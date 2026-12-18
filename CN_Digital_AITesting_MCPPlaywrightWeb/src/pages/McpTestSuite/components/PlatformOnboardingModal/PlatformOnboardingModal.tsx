import React, { useState } from 'react';
import { Modal, Tabs, Timeline, Tag, Typography, Collapse, Alert, Table, Divider, Space } from 'antd';
import {
    CheckCircleOutlined,
    CodeOutlined,
    RocketOutlined,
    TeamOutlined,
    FileTextOutlined,
    ExperimentOutlined,
    ToolOutlined,
} from '@ant-design/icons';
import styles from './PlatformOnboardingModal.module.less';

const { Paragraph, Text } = Typography;
const { Panel } = Collapse;

interface PlatformOnboardingModalProps {
    visible: boolean;
    onCancel: () => void;
}

// ============================================================
// 平台接入指南数据（基于 ExecutorBase 架构 + P3.3 精细化裁剪）
// ============================================================

const SIX_CLASS_ATTRIBUTES = [
    {
        key: 'CONTEXT',
        type: 'str',
        desc: 'context 标识符（如 "page" / "form" / "table"）',
        example: 'CONTEXT = "page"',
    },
    {
        key: 'SAMPLE_TEMPLATE',
        type: 'str',
        desc: '原始全量模板字符串（普通三引号字符串，非 f-string）',
        example: 'SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE',
    },
    {
        key: 'HELPER_NAMES',
        type: 'List[str]',
        desc: '所有 helper 函数名列表（按模板出现顺序）',
        example: 'HELPER_NAMES = ["_locate_input", "_locate_button", ...]',
    },
    {
        key: 'ACTION_BLOCKS',
        type: 'Dict[str, str]',
        desc: 'action → ACTION_BLOCK 代码块（首行已归一化为 if）',
        example: 'ACTION_BLOCKS = {"click": _PAGE_ACTION_CLICK, ...}',
    },
    {
        key: 'ACTION_HELPERS',
        type: 'Dict[str, List[str]]',
        desc: 'action → 依赖的 helper NAME 列表（含间接依赖）',
        example: 'ACTION_HELPERS = {"click": ["_locate_button", ...]}',
    },
    {
        key: 'FALLBACK_BLOCK',
        type: 'str',
        desc: 'else 分支到结尾的 fallback 代码块',
        example: 'FALLBACK_BLOCK = _PAGE_ACTION_FALLBACK',
    },
];

const ROLE_BREAKDOWN_COLUMNS = [
    {
        title: '阶段',
        dataIndex: 'phase',
        key: 'phase',
        width: 120,
    },
    {
        title: 'PO (Product Owner)',
        dataIndex: 'po',
        key: 'po',
        render: (text: string) => text ? <Tag color="purple">{text}</Tag> : <Text type="secondary">—</Text>,
    },
    {
        title: 'BA #1 (业务分析)',
        dataIndex: 'ba1',
        key: 'ba1',
        render: (text: string) => text ? <Tag color="blue">{text}</Tag> : <Text type="secondary">—</Text>,
    },
    {
        title: 'BA #2 (技术分析)',
        dataIndex: 'ba2',
        key: 'ba2',
        render: (text: string) => text ? <Tag color="cyan">{text}</Tag> : <Text type="secondary">—</Text>,
    },
];

const ROLE_BREAKDOWN_DATA = [
    {
        key: '1',
        phase: '需求定义',
        po: '定义平台业务范围',
        ba1: '梳理业务场景',
        ba2: '—',
    },
    {
        key: '2',
        phase: '元素定位',
        po: '—',
        ba1: '提供业务元素清单',
        ba2: '分析 DOM 结构 + helper 编写',
    },
    {
        key: '3',
        phase: 'ACTION 定义',
        po: '验收 action 覆盖度',
        ba1: '列出平台特有 action',
        ba2: '实现 ACTION_BLOCKS',
    },
    {
        key: '4',
        phase: '依赖分析',
        po: '—',
        ba1: '—',
        ba2: '绘制 helper 依赖图 + 填充 ACTION_HELPERS',
    },
    {
        key: '5',
        phase: '测试验证',
        po: '验收测试通过率',
        ba1: '编写业务测试用例',
        ba2: '编写单元测试（语法 + 行数 + 依赖）',
    },
    {
        key: '6',
        phase: '上线发布',
        po: '批准发布',
        ba1: '编写接入文档',
        ba2: '注册到 nl_tools_registry',
    },
];

const ONBOARDING_STEPS = [
    {
        dot: <FileTextOutlined />,
        children: (
            <Space direction="vertical" size="small">
                <Text strong>Step 1: 创建 Executor 文件</Text>
                <Text>在 <Text code>src/mcp_server/</Text> 创建 <Text code>{'<platform>'}_pageexecutor.py</Text></Text>
                <Text type="secondary">参考 intune_pageexecutor.py 的整体结构</Text>
            </Space>
        ),
    },
    {
        dot: <CodeOutlined />,
        children: (
            <Space direction="vertical" size="small">
                <Text strong>Step 2: 编写 _SAMPLE_CODE_TEMPLATE</Text>
                <Text>使用普通三引号字符串（<Text code>'''...'''</Text>），<Text strong>非 f-string</Text></Text>
                <Text type="secondary">占位符：<Text code>__INTENT_JSON__</Text> / <Text code>{'{FAST_TIMEOUT}'}</Text> / <Text code>{'{LOAD_TIMEOUT}'}</Text></Text>
            </Space>
        ),
    },
    {
        dot: <ToolOutlined />,
        children: (
            <Space direction="vertical" size="small">
                <Text strong>Step 3: 模板行切片 + 提取 helper</Text>
                <Text>使用 <Text code>BaseExecutor.find_template_line()</Text> 定位 action 起始行</Text>
                <Text>使用 <Text code>BaseExecutor.find_helper_block()</Text> 提取每个 helper 为独立常量</Text>
                <Text>使用 <Text code>BaseExecutor.build_header_base()</Text> 构建 HEADER_BASE</Text>
            </Space>
        ),
    },
    {
        dot: <RocketOutlined />,
        children: (
            <Space direction="vertical" size="small">
                <Text strong>Step 4: 声明 ExecutorBase 子类</Text>
                <Text>声明 6 个类属性（见下方表格）</Text>
                <Text>调用 <Text code>PlatformExecutor.register()</Text> 自动注册</Text>
                <Text type="success">ExecutorBase 自动计算 _HEADER_BASE / _HELPER_BLOCKS</Text>
            </Space>
        ),
    },
    {
        dot: <CodeOutlined />,
        children: (
            <Space direction="vertical" size="small">
                <Text strong>Step 5: 注册到 nl_tools_registry</Text>
                <Text>在 <Text code>nl_tools_registry.py</Text> 添加平台 context 路由</Text>
                <Text code>{`if effective_project == "<platform>":
    sample_code = action_codegen_build(
        "<platform>_page",
        intent,
        build_<platform>_page_executor_sample_code
    )`}</Text>
                <Text type="warning">务必使用独立 context（如 <Text code>intune_page</Text>），避免与 default 冲突</Text>
            </Space>
        ),
    },
    {
        dot: <ExperimentOutlined />,
        children: (
            <Space direction="vertical" size="small">
                <Text strong>Step 6: 编写单元测试</Text>
                <Text>参考 <Text code>test_table_executor_p3_action_codegen.py</Text></Text>
                <Text>覆盖：builder 注册 / 语法正确性（ast.parse）/ 行数减少 / helper 依赖 / intent 替换</Text>
                <Text type="success">验证：脚本行数减少 80%+，无功能回归</Text>
            </Space>
        ),
    },
];

const SIX_ATTRIBUTE_COLUMNS = [
    { title: '类属性', dataIndex: 'key', key: 'key', render: (t: string) => <Text code>{t}</Text> },
    { title: '类型', dataIndex: 'type', key: 'type', width: 120, render: (t: string) => <Tag>{t}</Tag> },
    { title: '说明', dataIndex: 'desc', key: 'desc' },
    { title: '示例', dataIndex: 'example', key: 'example', render: (t: string) => <Text code>{t}</Text> },
];

// ============================================================
// 代码示例
// ============================================================

const EXECUTOR_SUBCLASS_CODE = `from .template_base import ExecutorBase


class IntunePageExecutor(ExecutorBase):
    """Intune 平台 Page Executor。

    通过声明类属性接入 ExecutorBase 契约，
    自动获得 P3.3 精细化裁剪能力。
    """

    CONTEXT = "intune_page"
    SAMPLE_TEMPLATE = _SAMPLE_CODE_TEMPLATE
    HELPER_NAMES = _ALL_HELPERS
    ACTION_BLOCKS = {
        'click': _INTUNE_ACTION_CLICK,
        'navigate': _INTUNE_ACTION_NAVIGATE,
        'verify': _INTUNE_ACTION_VERIFY,
        # ... 其他 action
    }
    ACTION_HELPERS = _ACTION_HELPER_NAMES  # action → helper name 列表
    FALLBACK_BLOCK = _INTUNE_ACTION_FALLBACK


# 注册到 action_codegen（自动注册所有 action builder）
IntunePageExecutor.register()`;

const HELPER_ANALYSIS_CODE = `# 1. 定义 helper 名称列表（按模板出现顺序）
_ALL_HELPERS = [
    '_intune_detect_frame',
    '_intune_expand_sidebar',
    '_intune_navigate_sidebar',
    '_intune_click_button',
    '_intune_click_icon',
]

# 2. 提取每个 helper 为独立常量
_HELPER_DETECT_FRAME = BaseExecutor.find_helper_block(
    _TEMPLATE_LINES, '_intune_detect_frame', _HEADER_END
)
# ... 其他 helper

# 3. 构建 HEADER_BASE（移除所有 helper 定义）
_INTUNE_HEADER_BASE = BaseExecutor.build_header_base(
    _TEMPLATE_LINES, _ALL_HELPERS, _HEADER_END
)

# 4. 定义每个 action 的 helper 依赖（含间接依赖）
_ACTION_HELPER_NAMES = {
    'click': [
        '_intune_detect_frame',
        '_intune_click_button',
    ],
    'navigate': [
        '_intune_expand_sidebar',
        '_intune_navigate_sidebar',
    ],
    # ... 其他 action
}`;

// ============================================================
// 主组件
// ============================================================

const PlatformOnboardingModal: React.FC<PlatformOnboardingModalProps> = ({
    visible,
    onCancel,
}) => {
    const [activeTab, setActiveTab] = useState('steps');

    return (
        <Modal
            title={
                <Space>
                    <RocketOutlined />
                    <span>新平台接入指南</span>
                    <Tag color="green">ExecutorBase 架构</Tag>
                </Space>
            }
            open={visible}
            onCancel={onCancel}
            footer={null}
            width={960}
            className={styles.onboardingModal}
        >
            <Tabs
                activeKey={activeTab}
                onChange={setActiveTab}
                items={[
                    {
                        key: 'steps',
                        label: (
                            <span>
                                <RocketOutlined />
                                接入步骤
                            </span>
                        ),
                        children: (
                            <div className={styles.tabContent}>
                                <Alert
                                    message="架构理念"
                                    description="新平台接入只需声明 6 个类属性，ExecutorBase 自动计算派生属性并提供 build() / register() 统一入口。无需重复实现裁剪逻辑。"
                                    type="info"
                                    showIcon
                                    style={{ marginBottom: 16 }}
                                />
                                <Timeline items={ONBOARDING_STEPS} />
                            </div>
                        ),
                    },
                    {
                        key: 'attributes',
                        label: (
                            <span>
                                <CodeOutlined />
                                6 个类属性
                            </span>
                        ),
                        children: (
                            <div className={styles.tabContent}>
                                <Paragraph>
                                    <Text strong>ExecutorBase 子类必须声明以下 6 个类属性</Text>
                                    ，<Text code>__init_subclass__</Text> 会自动计算派生属性（<Text code>_HEADER_BASE</Text> /
                                    <Text code> _HELPER_BLOCKS</Text> / <Text code>_TEMPLATE_LINES</Text> 等）。
                                </Paragraph>
                                <Table
                                    columns={SIX_ATTRIBUTE_COLUMNS}
                                    dataSource={SIX_CLASS_ATTRIBUTES}
                                    pagination={false}
                                    size="small"
                                    style={{ marginBottom: 16 }}
                                />
                                <Collapse>
                                    <Panel header="完整代码示例：IntunePageExecutor 子类" key="1">
                                        <pre className={styles.codeBlock}>{EXECUTOR_SUBCLASS_CODE}</pre>
                                    </Panel>
                                </Collapse>
                            </div>
                        ),
                    },
                    {
                        key: 'helper',
                        label: (
                            <span>
                                <ToolOutlined />
                                Helper 分析
                            </span>
                        ),
                        children: (
                            <div className={styles.tabContent}>
                                <Alert
                                    message="关键原则"
                                    description="helper 依赖必须包含间接依赖。例如 _navigate_menu 内部调用 _locate_ofb_header_trigger，则这两个 helper 必须一起包含。"
                                    type="warning"
                                    showIcon
                                    style={{ marginBottom: 16 }}
                                />
                                <Paragraph>
                                    <Text strong>Helper 分析四步法：</Text>
                                </Paragraph>
                                <ol>
                                    <li>列出所有 helper 函数名（<Text code>async def</Text> 和 <Text code>def</Text>）</li>
                                    <li>提取每个 helper 为独立常量（<Text code>_HELPER_XXX</Text>）</li>
                                    <li>构建 HEADER_BASE（移除所有 helper 定义，保留 import + intent 解析）</li>
                                    <li>分析每个 action 的直接 + 间接依赖，填充 <Text code>_ACTION_HELPER_NAMES</Text></li>
                                </ol>
                                <Collapse>
                                    <Panel header="Helper 分析代码示例" key="1">
                                        <pre className={styles.codeBlock}>{HELPER_ANALYSIS_CODE}</pre>
                                    </Panel>
                                </Collapse>
                            </div>
                        ),
                    },
                    {
                        key: 'roles',
                        label: (
                            <span>
                                <TeamOutlined />
                                1 PO + 2 BA 分工
                            </span>
                        ),
                        children: (
                            <div className={styles.tabContent}>
                                <Alert
                                    message="人员配置"
                                    description="1 个 Product Owner 负责业务验收 + 发布决策；2 个 Business Analyst 分别负责业务分析和技术实现。"
                                    type="info"
                                    showIcon
                                    style={{ marginBottom: 16 }}
                                />
                                <Table
                                    columns={ROLE_BREAKDOWN_COLUMNS}
                                    dataSource={ROLE_BREAKDOWN_DATA}
                                    pagination={false}
                                    size="small"
                                />
                                <Divider />
                                <Paragraph>
                                    <Text strong>角色职责：</Text>
                                </Paragraph>
                                <ul className={styles.roleList}>
                                    <li>
                                        <Tag color="purple">PO</Tag>
                                        <Text strong> Product Owner</Text>：定义业务范围、验收 action 覆盖度、批准发布。
                                        关注“接入的平台能跑通哪些业务场景”。
                                    </li>
                                    <li>
                                        <Tag color="blue">BA #1</Tag>
                                        <Text strong> 业务分析师</Text>：梳理业务场景、提供业务元素清单、
                                        列出平台特有 action、编写业务测试用例 + 接入文档。
                                    </li>
                                    <li>
                                        <Tag color="cyan">BA #2</Tag>
                                        <Text strong> 技术分析师</Text>：分析 DOM 结构、编写 helper 函数、
                                        绘制 helper 依赖图、实现 ACTION_BLOCKS、编写单元测试、
                                        注册到 nl_tools_registry。
                                    </li>
                                </ul>
                            </div>
                        ),
                    },
                    {
                        key: 'verify',
                        label: (
                            <span>
                                <CheckCircleOutlined />
                                验收清单
                            </span>
                        ),
                        children: (
                            <div className={styles.tabContent}>
                                <Paragraph>
                                    <Text strong>接入完成后的验收清单：</Text>
                                </Paragraph>
                                <Timeline
                                    items={[
                                        {
                                            color: 'green',
                                            children: (
                                                <Space direction="vertical">
                                                    <Text strong>单元测试全部通过</Text>
                                                    <Text type="secondary">参考 test_table_executor_p3_action_codegen.py，覆盖 builder 注册 / 语法 / 行数 / 依赖 / intent 替换</Text>
                                                </Space>
                                            ),
                                        },
                                        {
                                            color: 'green',
                                            children: (
                                                <Space direction="vertical">
                                                    <Text strong>脚本行数减少 80%+</Text>
                                                    <Text type="secondary">对比全量模板，P3.3 裁剪后每个 action 的脚本应显著精简</Text>
                                                </Space>
                                            ),
                                        },
                                        {
                                            color: 'green',
                                            children: (
                                                <Space direction="vertical">
                                                    <Text strong>无功能回归</Text>
                                                    <Text type="secondary">运行全量测试套件，确认无新增失败用例</Text>
                                                </Space>
                                            ),
                                        },
                                        {
                                            color: 'green',
                                            children: (
                                                <Space direction="vertical">
                                                    <Text strong>context 路由正确</Text>
                                                    <Text type="secondary">使用独立 context（如 intune_page），避免与 default 冲突</Text>
                                                </Space>
                                            ),
                                        },
                                        {
                                            color: 'green',
                                            children: (
                                                <Space direction="vertical">
                                                    <Text strong>业务测试用例通过</Text>
                                                    <Text type="secondary">PO 验收：至少 3 个业务场景跑通</Text>
                                                </Space>
                                            ),
                                        },
                                        {
                                            color: 'green',
                                            children: (
                                                <Space direction="vertical">
                                                    <Text strong>MCP Server 重启验证</Text>
                                                    <Text type="secondary">重启 MCP Server，确认新 builder 正确注册</Text>
                                                </Space>
                                            ),
                                        },
                                    ]}
                                />
                            </div>
                        ),
                    },
                ]}
            />
        </Modal>
    );
};

export default PlatformOnboardingModal;
