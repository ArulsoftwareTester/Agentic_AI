import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';

import { Table, Button, Input, Select, Space, message, Tooltip, Tabs } from 'antd';
import { OrderedListOutlined, EllipsisOutlined, CloseOutlined, EnterOutlined, CheckCircleOutlined, ExclamationCircleOutlined, FileExcelOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table/interface';
// , TableRowSelection 
import { useQuery } from 'react-query';

import CustomModal from './CustomModal/CustomModal';
import { CustomPagination } from '@/components/CustomPagination/CustomPagination';
import {
    GetCaseTempByBatchId,
    GetCaseTempStatusSummary,
    ApplyBatchToLibrary,
    RevokeBatchFromLibrary,
    GetCaseArchiveModuleList
} from '@/api/projectApi';
import './index.less';
import ConfirmModalDU from './ConfirmModal/ConfirmModal';
import goIcon from '@/assets/icon/arrow-right.png';
import aiIcon from '@/assets/icon/ai.png';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import * as XLSX from 'xlsx';


interface TestCaseItem {
    Id: string;
    ProjectId: string;
    FileUploadId: string;
    TestId: string;           // Test Case ID
    TestName: string;         // Test Case Name
    TestCaseDetail: string;   // Test Steps
    Module: string;
    Priority: number;
    Status: string;
    ExpectedResult: string;   // Expected Results
    Preconditions: string;    // Preconditions
    RoleId: string;          // Role
    MD5: string;
    OptimizeBatchLogId: number;
    ReasonsOptimization: string;
    BaseVersion: number;
    BaseModifyTime: string;
    BaseModifierId: number;
    BaseCreateTime: string;
    BaseCreatorId: number;
    Token: string | null;
}

interface SearchConditions {
    testCaseId: string;
    testCaseName: string;
    testSteps: string;
    module: string;
    role: string;
    priority: string;
    pageSize: number;
    pageIndex: number;
    batchId?: number; // 添加批次ID搜索条件（可选）
}



// 角色选项
const ROLE_OPTIONS = [
    { value: 'Admin', label: 'Admin' },
    { value: 'Manager', label: 'Manager' },
    { value: 'Developer', label: 'Developer' },
    { value: 'Tester', label: 'Tester' },
    { value: 'User', label: 'User' },
    { value: 'Guest', label: 'Guest' },
    { value: 'Super Admin', label: 'Super Admin' }
];

// 优先级选项
const PRIORITY_OPTIONS = [
    { value: 'Critical', label: 'Critical' },
    { value: 'High', label: 'High' },
    { value: 'Medium', label: 'Medium' },
    { value: 'Low', label: 'Low' }
];

// Tabs 配置
const TABS_ITEMS = [
    {
        key: 'original',
        label: 'Original Test Cases',
    },
    {
        key: 'preprocessed',
        label: 'Preprocessed Test Cases',
    },
];

const TestCaseManagement: React.FC = () => {
    const navigate = useNavigate();
    const location = useLocation();
    const [batchId, setBatchId] = useState<number>(0);
    const [tagStatus, setTagStatus] = useState<string>('');
    const [activeTab, setActiveTab] = useState<string>('original');
    const [buttonType, setButtonType] = useState<'default' | 'apply' | 'revoke'>('default');

    // ConfirmModal弹窗状态
    const [confirmModalVisible, setConfirmModalVisible] = useState(false);
    const [selectedTestCase, setSelectedTestCase] = useState<TestCaseItem | null>(null);

    // 获取 projectId
    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 搜索条件
    const [searchConditions, setSearchConditions] = useState<SearchConditions>({
        testCaseId: '',
        testCaseName: '',
        testSteps: '',
        module: '',
        role: '',
        priority: '',
        pageSize: 50,
        pageIndex: 1,
        batchId: 0, // 默认批次ID为0
    });

    // 选中的行
    // const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);


    // 删除确认弹框
    const [deleteModalVisible, setDeleteModalVisible] = useState(false);
    const [preprocessTitle, setPreprocessTitle] = useState<string>('Preprocessing');

    // 详情抽屉
    const [detailDrawerVisible, setDetailDrawerVisible] = useState(false);
    const [detailDrawerTitle, setDetailDrawerTitle] = useState('');
    const [detailDrawerContent, setDetailDrawerContent] = useState('');

    useEffect(() => {
        if (location.state) {
            const { batchId: routeBatchId, itemId, title, status, buttonType: routeButtonType = 'default' } = location.state;

            // 设置batchId到状态中
            if (routeBatchId) {

                setBatchId(routeBatchId);

                // 同时设置到searchConditions中
                setSearchConditions(prev => ({
                    ...prev,
                    batchId: routeBatchId
                }));
            }
            if (title) {
                setPreprocessTitle(title);
            }

            setButtonType(routeButtonType);
            setTagStatus(status);

            console.log('Received params:', {
                batchId: routeBatchId,
                itemId,
                title,
                status
            });
        }
    }, [location.state]);



    // ConfirmModal弹窗关闭处理
    const handleConfirmModalClose = () => {
        setConfirmModalVisible(false);
        setSelectedTestCase(null);
    };

    // ConfirmModal提交处理
    const handleConfirmModalSubmit = (data: any) => {
        console.log('ConfirmModal提交的数据:', data);
        // 这里可以处理提交数据的逻辑
        message.success('操作成功');
        setConfirmModalVisible(false);
        setSelectedTestCase(null);
        refetchList(); // 刷新列表
    };

    // 保存草稿处理
    const handleSaveDraft = (data: any) => {
        console.log('保存草稿数据:', data);
        // 这里可以处理保存草稿的逻辑
        message.success('草稿保存成功');
    };

    // View按钮点击处理
    const handleViewClick = (record: TestCaseItem) => {
        setSelectedTestCase(record);
        // 传递caseTempId参数
        setConfirmModalVisible(true);
    };



    // 处理文本内容中的换行符
    const formatTextWithLineBreaks = (text: string) => {
        if (!text) return '';
        // 先将 \r\n 和 \r 统一转为 \n，再转为 <br>
        return text.replace(/\r\n|\r|\n/g, '<br>');
    };

    // 打开详细内容的抽屉
    const openDetailDrawer = (content: string, title: string) => {
        setDetailDrawerTitle(title);
        setDetailDrawerContent(formatTextWithLineBreaks(content || ''));
        setDetailDrawerVisible(true);
    };


    // 获取统计数据
    const {
        data: statusSummaryData,
        isLoading: isStatsLoading,
    } = useQuery(
        ['caseStatusSummary', batchId],
        async () => {
            if (!batchId || batchId <= 0) {
                return null;
            }
            const params = {
                batchId: batchId
            };

            console.log('获取统计数据的参数:', params);

            try {
                const response = await GetCaseTempStatusSummary(params);
                console.log('统计数据接口响应:', response);
                return response.data;
            } catch (error) {
                console.error('获取统计数据失败:', error);
                throw error;
            }
        },
        {
            enabled: !!getSelectedProject() && !!batchId && batchId > 0,
            // 当batchId变化时自动重新获取
            keepPreviousData: false,
        }
    );


    // 获取module列表
    const {
        data: moduleListData,
        isLoading: isModuleListLoading,
    } = useQuery(
        ['moduleList'],
        async () => {
            try {
                const response = await GetCaseArchiveModuleList({ projectId: getSelectedProject() });
                console.log('获取module列表接口响应:', response);
                return response.data;
            } catch (error) {
                console.error('获取module列表失败:', error);
                throw error;
            }
        },
        {
            enabled: !!getSelectedProject(),
            keepPreviousData: false,
        }
    );


    // 获取列表数据
    const {
        data: listData,
        isLoading: isListLoading,
        refetch: refetchList
    } = useQuery(
        ['testCaseList', searchConditions, activeTab],
        async () => {
            const status = activeTab === 'original' ? 0 : 2;

            const params: any = {
                pageSize: searchConditions.pageSize,
                pageIndex: searchConditions.pageIndex,
                sort: 'id',
                sortType: 'desc',
                totalCount: 0,
                IsTestCases: activeTab === 'original' ? 1 : 2,
                optimizeBatchLogId: batchId || searchConditions.batchId || 0,
                status,
                testCaseId: searchConditions.testCaseId || '',
                testcaseName: searchConditions.testCaseName || '',
                testStep: searchConditions.testSteps || '',
                module: searchConditions.module || '',
                role: searchConditions.role || '',
                priority: searchConditions.priority || ''
            };

            console.log('请求列表参数:', params);

            try {
                const response = await GetCaseTempByBatchId(params);
                console.log('列表接口响应:', response);
                return response.data;
            } catch (error) {
                console.error('获取列表数据失败:', error);
                throw error;
            }
        },
        {
            enabled: !!getSelectedProject() && !!batchId && batchId > 0,
            keepPreviousData: false,
        }
    );

    // 获取统计数据后设置默认值
    const getStatusSummary = () => {
        if (statusSummaryData?.Data) {
            return {
                TotalCases: statusSummaryData.Data.Total || 0,
                ProcessedCases: statusSummaryData.Data.ProcessedCases || 0,
                PreprocessedCases: statusSummaryData.Data.NotOptimized || 0,
                RemainingCases: statusSummaryData.Data.RemainingCases || 0,
                ProgressPercentage: statusSummaryData.Data.Optimized || 0
            };
        }

        // 如果没有数据，返回默认值
        return {
            TotalCases: 0,
            ProcessedCases: 0,
            PreprocessedCases: 0,
            RemainingCases: 0,
            ProgressPercentage: 0
        };
    };

    const statusSummary = getStatusSummary();


    // 优化状态映射（根据您的需求可能需要调整）
    // const OPTIMIZATION_STATUS = {
    //     0: { text: 'Not Optimized', color: '#8c8c8c' },
    //     1: { text: 'Optimizing', color: '#faad14' },
    //     2: { text: 'Optimized', color: '#52c41a' },
    //     3: { text: 'Failed', color: '#ff4d4f' }
    // };
    // 导出Excel功能
    const handleExportExcel = async () => {
        try {

            const status = activeTab === 'original' ? 0 : 2;
            const exportParams: any = {
                pageSize: 999,
                pageIndex: 1,
                sort: 'id',
                sortType: 'desc',
                IsTestCases: activeTab === 'original' ? 1 : 2,
                optimizeBatchLogId: batchId || searchConditions.batchId || 0,
                status,
                testCaseId: searchConditions.testCaseId || '',
                testcaseName: searchConditions.testCaseName || '',
                testStep: searchConditions.testSteps || '',
                module: searchConditions.module || '',
                role: searchConditions.role || '',
                priority: searchConditions.priority || ''
            };

            const response = await GetCaseTempByBatchId(exportParams);
            console.log('导出列表接口响应:', response);

            if (!response.data?.Data || response.data.Data.length === 0) {
                message.warning('No data to export');
                // hideLoading();
                return;
            }

            const exportData = response.data.Data;

            const excelData = exportData.map((item: TestCaseItem) => {
                return {
                    'Id': item.Id || '',
                    'ProjectId': item.ProjectId || '',
                    'FileUploadId': item.FileUploadId || '',
                    'TestId': item.TestId || '',
                    'TestName': item.TestName || '',
                    'TestCaseDetail': item.TestCaseDetail || '',
                    'Module': item.Module || '',
                    'Priority': item.Priority || '',
                    'Status': item.Status || '',
                    'ExpectedResult': item.ExpectedResult || '',
                    'Preconditions': item.Preconditions || '',
                    'RoleId': item.RoleId || '',
                    'MD5': item.MD5 || '',
                    'OptimizeBatchLogId': item.OptimizeBatchLogId || '',
                    'ReasonsOptimization': item.ReasonsOptimization || '',
                    'BaseVersion': item.BaseVersion || '',
                    'BaseModifyTime': item.BaseModifyTime || '',
                    'BaseModifierId': item.BaseModifierId || '',
                    'BaseCreateTime': item.BaseCreateTime || '',
                    'BaseCreatorId': item.BaseCreatorId || '',
                    'Token': item.Token || ''
                };
            });

            const worksheet = XLSX.utils.json_to_sheet(excelData);
            const workbook = XLSX.utils.book_new();

            XLSX.utils.book_append_sheet(workbook, worksheet, 'Test Cases');

            const excelBuffer = XLSX.write(workbook, { bookType: 'xlsx', type: 'array' });
            const data = new Blob([excelBuffer], { type: 'application/octet-stream' });

            const date = new Date();
            const dateStr = `${date.getFullYear()}-${(date.getMonth() + 1).toString().padStart(2, '0')}-${date.getDate().toString().padStart(2, '0')}`;
            const fileName = `Test_Cases_${activeTab}_${dateStr}.xlsx`;

            // 使用原生下载方式
            const url = window.URL.createObjectURL(data);
            const link = document.createElement('a');
            link.href = url;
            link.setAttribute('download', fileName);
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            window.URL.revokeObjectURL(url);

            // hideLoading();
            message.success(`Successfully exported ${exportData.length} records`);

        } catch (error) {
            console.error('Export failed:', error);
            message.error('Export failed');
        }
    };


    // 表格列定义
    const columns: ColumnsType<TestCaseItem> = [
        {
            title: 'Test Case ID',
            dataIndex: 'TestId',
            key: 'TestId',
            width: 120,
            render: (text: string) => <span style={{ fontWeight: 500 }}>{text || '-'}</span>,
        },
        {
            title: 'Test Case Name',
            dataIndex: 'TestName',
            key: 'TestName',
            width: 180,
            render: (text: string) => <span style={{ fontWeight: 500 }}>{text || '-'}</span>,
        },
        // 在 columns 定义中，为每个有省略号按钮的渲染函数添加一个包装类
        {
            title: 'Test Steps',
            dataIndex: 'TestCaseDetail',
            key: 'TestCaseDetail',
            width: 300,
            render: (text: string, record: TestCaseItem) => (
                <div style={{ position: 'relative', paddingRight: '30px', paddingBottom: '24px', minHeight: '80px' }}>
                    <div
                        style={{
                            display: '-webkit-box',
                            WebkitBoxOrient: 'vertical',
                            WebkitLineClamp: 3,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            cursor: 'pointer',
                            whiteSpace: 'pre-wrap',
                            wordBreak: 'break-word',
                            lineHeight: '24px', // 固定行高
                            maxHeight: '72px', // 3行的高度
                        }}
                    >
                        {text || '-'}
                    </div>
                    <Button
                        type="link"
                        className='moreBtn'
                        icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
                        onClick={() => openDetailDrawer(text, `Test Steps - ${record.TestId}`)}
                    />
                </div>
            ),
        },
        {
            title: 'Expected Results',
            dataIndex: 'ExpectedResult',
            key: 'ExpectedResult',
            width: 300,
            render: (text: string, record: TestCaseItem) => (
                <div style={{ position: 'relative' }}>
                    <div
                        style={{
                            display: '-webkit-box',
                            WebkitBoxOrient: 'vertical',
                            WebkitLineClamp: 4,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            cursor: 'pointer',
                            whiteSpace: 'pre-wrap',
                            wordBreak: 'break-word',
                            lineHeight: '24px', // 固定行高
                            maxHeight: '96px', // 3行的高度
                        }}
                    >
                        {text || '-'}
                    </div>
                    {text && (
                        <Button
                            type="link"
                            className='moreBtn'
                            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
                            onClick={() => openDetailDrawer(text, `Expected Results - ${record.TestId}`)}
                        />
                    )}
                </div>
            ),
        },
        {
            title: 'Role',
            dataIndex: 'RoleId',
            key: 'RoleId',
            width: 100,
            render: (roleId: string) => {
                // 映射RoleId到角色名称
                const roleMap: Record<string, string> = {
                    '1': 'Admin',
                    '2': 'Manager',
                    '3': 'Developer',
                    '4': 'Tester',
                    '5': 'User',
                    '6': 'Guest',
                    '7': 'Super Admin'
                };
                const roleName = roleMap[roleId] || roleId;
                return <span style={{ fontWeight: 500 }}>{roleName || '-'}</span>;
            },
        },
        {
            title: 'Module',
            dataIndex: 'Module',
            key: 'Module',
            width: 120,

        },
        {
            title: 'Priority',
            dataIndex: 'Priority',
            key: 'Priority',
            width: 100,
            render: (priority: number) => {
                return (
                    <div style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '8px'
                    }}>
                        <div
                            style={{
                                width: '8px',
                                height: '8px',
                                borderRadius: '50%',

                                flexShrink: 0
                            }}
                        />
                        <span style={{

                            fontWeight: 600,
                            fontSize: '13px'
                        }}>
                            {priority}
                        </span>
                    </div>
                );
            },
        },
        {
            title: 'Preconditions',
            dataIndex: 'Preconditions',
            key: 'Preconditions',
            width: 200,
            render: (text: string, record: TestCaseItem) => (
                <div style={{ position: 'relative' }}>
                    <div
                        style={{
                            display: '-webkit-box',
                            WebkitBoxOrient: 'vertical',
                            WebkitLineClamp: 2,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            cursor: 'pointer',
                            whiteSpace: 'pre-wrap',
                            wordBreak: 'break-word',
                            minHeight: '40px'
                        }}
                    >
                        {text || '-'}
                    </div>
                    {text && (
                        <Button
                            type="link"
                            className='moreBtn'
                            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
                            onClick={() => openDetailDrawer(text, `Preconditions - ${record.TestId}`)}
                        />
                    )}
                </div>
            ),
        },
        {
            title: 'Reasons for Optimization',
            dataIndex: 'ReasonsOptimization',
            key: 'ReasonsOptification',
            width: 180,
            render: (text: string, record: TestCaseItem) => {
                // 检查text是否为空或仅为空白字符
                const hasContent = text && text.trim().length > 0;

                return (
                    hasContent && (
                        <div
                            style={{
                                position: 'relative',
                                backgroundColor: '#EBF1FC', // 只有在有内容时应用背景颜色
                                padding: '12px 16px', // 增加了内边距以提高高度
                                borderRadius: '4px',
                                display: 'flex',
                                alignItems: 'flex-start',
                                gap: '10px', // 稍微增加间隙
                            }}
                        >
                            {/* 小图标（替换为你自己的图标路径） */}
                            <img
                                src={aiIcon} // 或其他小 icon，比如 info icon
                                alt="reason"
                                style={{
                                    width: '18px', // 稍微增大图标尺寸
                                    height: '18px',
                                    flexShrink: 0,
                                    marginTop: '3px', // 微调对齐
                                }}
                            />
                            <div
                                style={{
                                    flex: 1,
                                    display: '-webkit-box',
                                    WebkitBoxOrient: 'vertical',
                                    WebkitLineClamp: 2,
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'pre-wrap',
                                    wordBreak: 'break-word',
                                    cursor: 'pointer',
                                    lineHeight: '1.5',
                                    minHeight: '40px',
                                }}
                                onClick={() => openDetailDrawer(text, `Reasons for Optimization - ${record.TestId}`)}
                            >
                                {text}
                            </div>
                        </div>
                    )
                );
            },
        },
        {
            title: 'Optimization Status',
            key: 'OptimizationStatus',
            width: 150,
            render: (_: any, record: TestCaseItem) => {
                // 将Status转换为数字
                const status = typeof record.Status === "string" ? parseInt(record.Status) : record.Status;

                // 根据状态值决定显示内容
                if (status === 2) {
                    // 状态2：Optimized
                    return (
                        <div style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                            padding: '4px 8px',
                            backgroundColor: '#F8FDF5', // 背景色
                        }}>

                            <span style={{
                                color: '#2B7B03', // 字体颜色
                                fontWeight: 600,
                                fontSize: '12px',
                                lineHeight: '16px'
                            }}>
                                <CheckCircleOutlined style={{ paddingRight: '10px' }} />
                                Optimized
                            </span>
                        </div>
                    );
                } else if (status === 0) {
                    // 状态0：Not Optimized
                    return (
                        <div style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                            padding: '4px 8px',
                            backgroundColor: '#FFFAF9', // 背景色
                            borderRadius: '4px',
                            border: '1px solid #e8e8e8'
                        }}>

                            <span style={{
                                color: '#F6C7C5', // 字体颜色
                                fontWeight: 600,
                                fontSize: '12px',
                                lineHeight: '16px'
                            }}>
                                <ExclamationCircleOutlined style={{ paddingRight: '10px' }} />
                                Not Optimized
                            </span>
                        </div>
                    );
                } else {
                    // 其他状态
                    return (
                        <div></div>
                    );
                }
            },
        },
        {
            title: 'Operation',
            key: 'operation',
            width: 120,
            fixed: 'right',
            render: (_: any, record: TestCaseItem) => (
                <Space size="middle">
                    <a
                        onClick={() => handleViewClick(record)}
                        className="operation-link"
                        style={{
                            color: '#006BD3',
                            fontSize: '12px',
                            fontWeight: 500
                        }}
                    >
                        <OrderedListOutlined /> view
                    </a>
                </Space>
            ),
        },

    ];


    // 搜索
    const handleSearch = () => {
        setSearchConditions(prev => ({ ...prev, pageIndex: 1 }));
    };

    // 重置函数也需要更新
    const handleReset = () => {
        setSearchConditions({
            testCaseId: '',
            testCaseName: '',
            testSteps: '',
            module: '',
            role: '',
            priority: '',
            pageSize: 50,
            pageIndex: 1,
            batchId: batchId, // 重置时保留从路由获取的batchId
        });
    };

    // 表格行选择
    // const rowSelection: TableRowSelection<TestCaseItem> = {
    //     selectedRowKeys,
    //     onChange: (selectedKeys: React.Key[]) => {
    //         setSelectedRowKeys(selectedKeys);
    //     },
    // };

    // 分页变化
    const handlePageChange = (page: number, pageSize: number) => {
        setSearchConditions(prev => ({
            ...prev,
            pageIndex: page,
            pageSize: pageSize,
        }));
    };

    // Tab 切换
    const handleTabChange = (key: string) => {
        setActiveTab(key);
        // 不要设置 status，因为它不在 SearchConditions 中
        handleReset(); // 重置搜索条件，并保留 batchId
    };

    // Apply to Library按钮点击处理
    const handleApplyToLibrary = async () => {
        if (!batchId || batchId <= 0) {
            message.warning('Please select a batch first');
            return;
        }
        const res = await ApplyBatchToLibrary({
            batchId: batchId,
            libraryId: "",
            projectId: getSelectedProject(),

        });

        if (res.data.Tag === 1) {
            message.success(`Applying batch ${batchId} to library...`);
            setTimeout(() => {
                navigate('/library');
            }, 500);
        }
    };

    // Revoke Last Application按钮点击处理
    const handleRevokeLastApplication = async () => {

        // if (!batchId) {
        //     message.warning('Please select a batch first');
        //     return;
        // }
        setDeleteModalVisible(true);


    };

    const handleDeleteConfirm = async (reason: string) => {
        try {
            console.log('Revoking batch', batchId, 'application with reason:', reason);

            // 调用 RevokeBatchFromLibrary API，传入reason
            const response = await RevokeBatchFromLibrary({
                batchId: batchId,
                reason: reason  // 添加reason参数
            });

            if (response.data.Tag === 1) {
                message.success(`操作成功`);

                // 关闭弹窗
                setDeleteModalVisible(false);

                // 可以选择刷新数据或进行其他操作
                refetchList();
            } else {
                message.error('操作失败');
            }
        } catch (error) {
            console.error('Error revoking batch:', error);
            message.error('An error occurred while revoking the batch');
        }
    };

    // 根据按钮类型渲染不同的按钮
    const renderHeaderButton = () => {
        if (buttonType === 'revoke') {
            return (
                <Button
                    className="revoke-button"
                    onClick={handleRevokeLastApplication}
                    // disabled={!batchId || batchId <= 0}
                    loading={isStatsLoading || isListLoading}
                    icon={<EnterOutlined />}
                    style={{
                        backgroundColor: 'white',
                        border: '1px solid #ff4d4f',
                        color: '#ff4d4f',
                        fontWeight: 'bold',
                        borderRadius: '13px'
                    }}
                >
                    Revoke Last Application
                </Button>
            );
        } else {
            return (
                <CommonButton
                    className="apply-button"
                    onClick={handleApplyToLibrary}
                    disabled={!batchId || batchId <= 0}
                    loading={isStatsLoading || isListLoading}
                    style={{
                        padding: '0 24px',
                        height: '32px'
                    }}
                >
                    <img src={goIcon} alt="go" />
                    Apply to Library
                </CommonButton>

            );
        }
    };



    // 格式化数字显示
    const formatNumber = (num: number) => {
        return num.toLocaleString();
    };

    return (
        <div className="testcase-container">
            <h1>
                <span className='header-title' onClick={() => navigate('/')} style={{ cursor: 'pointer' }}></span>
                {preprocessTitle}
                {/* Preprocessing */}
                <span
                    className='header-tag'
                    style={{
                        backgroundColor: tagStatus === 'Completed' ? '#39B54A' : undefined,
                        color: tagStatus === 'Completed' ? 'white' : undefined
                    }}
                >
                    {tagStatus === 'Completed' ? 'Completed' : 'In progress'}
                </span>
            </h1>

            <div className="header-total">
                <div className="stats-container">
                    <div className="stats-item">
                        <span className="stats-label stats-label-green">
                            <CheckCircleOutlined style={{ paddingRight: '10px' }} />Optimized {formatNumber(statusSummary.ProgressPercentage)}
                        </span>
                        {/* <span className="stats-number">
                            {formatNumber(statusSummary.PreprocessedCases)}
                        </span> */}
                    </div>

                    <div className="stats-item">
                        <span className="stats-label stats-label-red">
                            <ExclamationCircleOutlined style={{ paddingRight: '10px' }} />Not optimized {formatNumber(statusSummary.PreprocessedCases)}
                        </span>

                    </div>

                    <div className="divider"></div>
                    <div className="stats-item">
                        <span className="stats-label">Total</span>
                        <span className="stats-number">
                            {formatNumber(statusSummary.TotalCases)}
                        </span>
                    </div>
                </div>
                {/* <Button
                    className="apply-button"
                    onClick={handleApplyToLibrary}
                    disabled={!batchId || batchId <= 0}
                    loading={isStatsLoading || isListLoading}
                >
                    Apply to Library
                </Button> */}
                {renderHeaderButton()}
            </div>

            {/* Tabs */}
            <div className="testcase-tabs">
                <Tabs
                    activeKey={activeTab}
                    onChange={handleTabChange}
                    items={TABS_ITEMS}
                    tabBarStyle={{
                        marginBottom: 0,
                    }}
                    style={{
                        borderBottom: '1px solid #d9d9d9',
                    }}
                    className="custom-tabs"
                />
            </div>

            {/* 搜索栏 */}
            <div className="testcase-search-panel">
                <div className="search-row">
                    <div className="search-item">
                        <label>Test Case ID</label>
                        <Tooltip title="Enter Test Case ID to search" placement="topLeft">
                            <Input
                                placeholder="TC-001"
                                value={searchConditions.testCaseId}
                                onChange={(e) => setSearchConditions(prev => ({ ...prev, testCaseId: e.target.value }))}
                                style={{ width: 150 }}
                            />
                        </Tooltip>
                    </div>

                    <div className="search-item">
                        <label>Test Case Name</label>
                        <Tooltip title="Enter Test Case Name to search" placement="topLeft">
                            <Input
                                placeholder="Login functionality"
                                value={searchConditions.testCaseName}
                                onChange={(e) => setSearchConditions(prev => ({ ...prev, testCaseName: e.target.value }))}
                                style={{ width: 180 }}
                            />
                        </Tooltip>
                    </div>

                    <div className="search-item">
                        <label>Test Steps</label>
                        <Tooltip title="Enter Test Steps to search" placement="topLeft">
                            <Input.TextArea
                                placeholder="Test steps description"
                                value={searchConditions.testSteps}
                                onChange={(e) => setSearchConditions(prev => ({ ...prev, testSteps: e.target.value }))}
                                autoSize={{ minRows: 1, maxRows: 3 }}
                                style={{ width: 200 }}
                            />
                        </Tooltip>
                    </div>

                    <div className="search-item" >
                        <label>Module</label>
                        <Select
                            placeholder="Select Module"
                            value={searchConditions.module}
                            onChange={(value) => setSearchConditions(prev => ({ ...prev, module: value }))}
                            style={{ width: 200 }}
                            allowClear
                            loading={isModuleListLoading}
                        >
                            {moduleListData?.Data?.map((module: string) => (
                                <Select.Option key={module} value={module}>
                                    {module}
                                </Select.Option>
                            )) || []}
                        </Select>
                    </div>

                    <div className="search-item">
                        <label>Role</label>
                        <Select
                            placeholder="Select Role"
                            value={searchConditions.role}
                            onChange={(value) => setSearchConditions(prev => ({ ...prev, role: value }))}
                            style={{ width: 120 }}
                            allowClear
                        >
                            {ROLE_OPTIONS.map(option => (
                                <Select.Option key={option.value} value={option.value}>
                                    {option.label}
                                </Select.Option>
                            ))}
                        </Select>
                    </div>

                    <div className="search-item">
                        <label>Priority</label>
                        <Select
                            placeholder="Select Priority"
                            value={searchConditions.priority}
                            onChange={(value) => setSearchConditions(prev => ({ ...prev, priority: value }))}
                            style={{ width: 100 }}
                            allowClear
                        >
                            {PRIORITY_OPTIONS.map(option => (
                                <Select.Option key={option.value} value={option.value}>
                                    {option.label}
                                </Select.Option>
                            ))}
                        </Select>
                    </div>

                    <div className="search-buttons">
                        <Space>
                            <Button
                                onClick={handleReset}
                                shape="round"
                            >
                                Reset
                            </Button>
                            <CommonButton
                                shape="round"
                                onClick={handleSearch}
                                style={{
                                    padding: '0 24px',
                                    height: '32px'
                                }}
                            >
                                Search
                            </CommonButton>
                            <Button
                                icon={<FileExcelOutlined />}
                                shape="round"
                                style={{
                                    background: '#fff',
                                    marginRight: '15px',
                                    border: '1px solid #BCC2CC',
                                    color: '#2F3133',
                                    boxShadow: '0px 4px 10px 0px rgba(0, 0, 0, 0.2)',
                                    display: 'inline-flex',
                                    alignItems: 'center',
                                    height: '32px'
                                }}
                                onClick={handleExportExcel}
                            >
                                Export as Excel
                            </Button>
                        </Space>
                    </div>
                </div>
            </div>

            {/* 表格 */}
            <div className={`table-wrapper ${activeTab === 'preprocessed' ? 'preprocessed-tab-active' : ''}`}>

                {/* 表格 */}
                <div className={`testcase-table`}>
                    <Table
                        bordered
                        columns={columns}
                        dataSource={listData?.Data || []}
                        loading={isListLoading}
                        rowKey="Id"
                        pagination={false} // 禁用Ant Design默认分页
                        scroll={{ x: 1500, y: 'calc(133vh - 500px)' }} // 调整高度
                        className={activeTab === 'preprocessed' ? 'preprocessed-table' : ''}
                    />
                </div>

                {/* 分页 - 现在在表格容器内部 */}
                <div className="testcase-pagination">
                    <CustomPagination
                        current={searchConditions.pageIndex}
                        pageSize={searchConditions.pageSize}
                        total={listData?.Total || 0}
                        onChange={handlePageChange}

                    />
                </div>
            </div>




            {/* 删除确认弹框 */}
            <CustomModal
                visible={deleteModalVisible}
                title="Really Revoke Last Application？"
                content="The applied test cases will be revoked"
                onConfirm={handleDeleteConfirm} // 现在接收reason参数
                onCancel={() => {
                    setDeleteModalVisible(false);
                }}
            />

            {/* 详情抽屉 */}
            <div
                className={`detail-drawer ${detailDrawerVisible ? 'detail-drawer-open' : ''}`}
            >
                <div className="detail-drawer-header">
                    <h3>{detailDrawerTitle}</h3>
                    <CloseOutlined
                        className="detail-drawer-close-btn"
                        onClick={() => setDetailDrawerVisible(false)}
                    />
                </div>
                <div
                    className="detail-drawer-content"
                    dangerouslySetInnerHTML={{ __html: detailDrawerContent || '' }}
                />
            </div>

            {/* ConfirmModal弹窗 */}
            <ConfirmModalDU
                visible={confirmModalVisible}
                onCancel={handleConfirmModalClose}
                onConfirm={handleConfirmModalSubmit}
                onSaveDraft={handleSaveDraft}
                testCase={selectedTestCase}
                caseTempId={selectedTestCase?.Id} // 传递Id作为caseTempId
                changeTitle={`View/Update: ${selectedTestCase?.TestName || ''}`}
                pageSource="other"


            />
        </div>
    );
};

export default TestCaseManagement;