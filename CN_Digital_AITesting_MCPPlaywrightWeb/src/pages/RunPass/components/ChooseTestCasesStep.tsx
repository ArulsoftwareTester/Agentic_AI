import { useState, useEffect, forwardRef, useImperativeHandle } from 'react';
import { Card, Input, Modal, Table, Select, DatePicker, Button, message } from 'antd';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import { UserOutlined } from '@ant-design/icons';
import './ChooseTestCasesStep.less';
import styles from './index.module.less';
import dayjs from 'dayjs';
import { GetAllSuiteInfo, DeleteByModule} from '@/api/projectApi';
import { useQuery } from 'react-query';

const { RangePicker } = DatePicker;
const { Option } = Select;

// 更新后的接口定义 - 模块数据
interface ModuleInfo {
    Module: string;           // 模块名称
    LockedCount: number;      // 锁定用例数量
    Tester: string | null;    // 测试人员
    Id: string | null;        // ID
}

// 新的API响应数据结构
interface ApiResponseData {
    BatchRunModule: ModuleInfo[];      // Batch Run中的模块
    AllProjectModule: ModuleInfo[];    // 所有项目模块
}

interface ApiResponse {
    Total: number;
    Data: ApiResponseData;
    Tag: number;
    Message: string;
    Description: string | null;
}

// 更新TestCaseItem接口以匹配新数据结构
interface TestCaseItem {
    id: number;
    name: string;              // 模块名称 (Module)
    role: string;              // 可以固定为 'Testing Engineer' 或根据实际情况
    count: number;             // 锁定用例数量 (LockedCount)
    description: string;       // 描述，可以固定为 "Locked script test cases"
    testerName: string;        // 测试人员 (Tester)
    isSelected: boolean;       // 是否选中
    isManualSelected: boolean; // 是否手动添加
    moduleId?: string | null;  // 模块ID (Id)
    module?: string | null;    // 模块名称 (Module)
    actualCount?: number;      // 实际数量
    isBatchRunModule?: boolean; // 是否属于Batch Run
    testCaseIds?: string;      // 可能不再需要
}

interface ChooseTestCasesStepProps {
    batchRunId?: string;
    onDataChange?: (batchRunModules: TestCaseItem[], allProjectModules: TestCaseItem[]) => void;
}

const ChooseTestCasesStep = forwardRef<{
    getBatchRunModules: () => TestCaseItem[];
    getAllProjectModules: () => TestCaseItem[];
}, ChooseTestCasesStepProps>(({ batchRunId, onDataChange }, ref) => {
    // 分开存储以便渲染
    const [batchRunModules, setBatchRunModules] = useState<TestCaseItem[]>([]);
    const [allProjectModules, setAllProjectModules] = useState<TestCaseItem[]>([]);

    // Modal状态
    const [modalVisible, setModalVisible] = useState(false);
    const [selectedModule, setSelectedModule] = useState<TestCaseItem | null>(null);

    // 查询条件状态
    const [searchParams, setSearchParams] = useState({
        testCaseId: '',
        testCaseName: '',
        testSteps: '',
        module: 'All',
        priority: 'All',
        status: 'All',
        dateRange: null as [dayjs.Dayjs, dayjs.Dayjs] | null,
    });

    // 表格数据状态
    const [tableData, setTableData] = useState<any[]>([]);
    const [tableLoading, setTableLoading] = useState(false);
    const [pagination, setPagination] = useState({ current: 1, pageSize: 10, total: 0 });

    // 从localStorage获取项目ID
    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 转换ModuleInfo为TestCaseItem
    const convertModuleToTestCaseItem = (module: ModuleInfo, index: number, isBatchRunModule: boolean = false): TestCaseItem => {
        return {
            id: index + 1,
            name: module.Module,
            role: 'Testing Engineer', // 可以固定角色
            count: module.LockedCount || 0,
            description: 'Locked script test cases',
            testerName: module.Tester || '',
            isSelected: isBatchRunModule,
            isManualSelected: false,
            moduleId: module.Id,
            actualCount: module.LockedCount || 0,
            isBatchRunModule: isBatchRunModule,
        };
    };

    // 使用react-query获取模块列表
    const { refetch } = useQuery(
        ['moduleList', batchRunId],
        async () => {
            if (!batchRunId) {
                message.warning('Please complete configuration first');
                return { Data: { BatchRunModule: [], AllProjectModule: [] } };
            }

            const projectId = getSelectedProject();
            if (!projectId) {
                message.warning('Please select a project first');
                return { Data: { BatchRunModule: [], AllProjectModule: [] } };
            }

            const response = await GetAllSuiteInfo({
                projectId: projectId,
                batchRunId: batchRunId
            });
            return response.data as ApiResponse;
        },
        {
            enabled: !!batchRunId,
            onSuccess: (data) => {
                console.log('Module data fetched:', data);

                if (data?.Data) {
                    const { BatchRunModule, AllProjectModule } = data.Data;

                    // 提取已绑定模块的名称集合
                    const batchRunModuleNames = new Set(
                        (BatchRunModule || []).map(m => m.Module)
                    );

                    // 转换 BatchRunModule
                    const batchRunTestCases = (BatchRunModule || []).map((module, index) =>
                        convertModuleToTestCaseItem(module, index, true)
                    );

                    // 过滤 AllProjectModule：排除已绑定的模块
                    const filteredAllProjectModules = (AllProjectModule || []).filter(
                        module => !batchRunModuleNames.has(module.Module)
                    );

                    const allProjectTestCases = filteredAllProjectModules.map((module, index) =>
                        convertModuleToTestCaseItem(module, index + batchRunTestCases.length, false)
                    );

                    // 设置状态
                    setBatchRunModules(batchRunTestCases);
                    setAllProjectModules(allProjectTestCases);

                    // 触发回调
                    if (onDataChange) {
                        onDataChange(batchRunTestCases, allProjectTestCases);
                    }
                } else {
                    message.info('No modules found');
                    setBatchRunModules([]);
                    setAllProjectModules([]);
                    if (onDataChange) {
                        onDataChange([], []);
                    }
                }
            },
            onError: (error: any) => {
                message.error('Failed to load modules: ' + (error?.message || 'Unknown error'));
                console.error('Error fetching module data:', error);
                setBatchRunModules([]);
                setAllProjectModules([]);
                if (onDataChange) {
                    onDataChange([], []);
                }
            }
        }
    );

    // 当batchRunId变化时重新获取数据
    useEffect(() => {
        if (batchRunId) {
            refetch();
        } else {
            setBatchRunModules([]);
            setAllProjectModules([]);
            if (onDataChange) {
                onDataChange([], []);
            }
        }
    }, [batchRunId, refetch, onDataChange]);

    // 暴露方法给父组件
    useImperativeHandle(ref, () => ({
        getBatchRunModules: () => batchRunModules,
        getAllProjectModules: () => allProjectModules,
    }));

    // 表格列定义
    const columns = [
        {
            title: 'Test Case ID',
            dataIndex: 'testCaseId',
            key: 'testCaseId',
            width: 120,
        },
        {
            title: 'Test Case Name',
            dataIndex: 'testCaseName',
            key: 'testCaseName',
            width: 180,
        },
        {
            title: 'Test Steps',
            dataIndex: 'testSteps',
            key: 'testSteps',
            width: 150,
        },
        {
            title: 'Module',
            dataIndex: 'module',
            key: 'module',
            width: 120,
        },
        {
            title: 'Priority',
            dataIndex: 'priority',
            key: 'priority',
            width: 100,
        },
        {
            title: 'Status',
            dataIndex: 'status',
            key: 'status',
            width: 100,
        },
        {
            title: 'Test Date',
            dataIndex: 'testDate',
            key: 'testDate',
            width: 120,
        },
    ];

    // 更新勾选状态
    const handleItemSelect = async (id: number) => {
        // 找到被点击的项（在状态更新前）
        const clickedItem = [...batchRunModules, ...allProjectModules].find(item => item.id === id);

        // 如果是 BatchRunModule 并且正在被取消选中，则需要调用删除接口
        if (clickedItem && clickedItem.isBatchRunModule && clickedItem.isSelected) {
            try {
                // 调用删除接口
                const deleteResponse = await DeleteByModule({
                    module: clickedItem.name, // 使用模块名称
                    batchId: batchRunId! // 使用当前的 batchRunId
                });

                if (deleteResponse.data?.Tag === 1) {
                    message.success('Module removed successfully');
                    // 删除成功，继续更新前端状态
                } else {
                    message.error(deleteResponse.data?.Message || 'Failed to remove module');
                    // 删除失败，不更新前端状态，直接返回
                    return;
                }
            } catch (error: any) {
                console.error('Delete module error:', error);
                message.error(error?.message || 'An error occurred while removing the module');
                // 删除失败，不更新前端状态，直接返回
                return;
            }
        }

        // 如果不是 BatchRunModule 的取消操作，或者删除操作成功，则更新状态
        const updatedBatchRun = batchRunModules.map(item =>
            item.id === id ? { ...item, isSelected: !item.isSelected } : item
        );
        const updatedAllProject = allProjectModules.map(item =>
            item.id === id ? { ...item, isSelected: !item.isSelected } : item
        );

        setBatchRunModules(updatedBatchRun);
        setAllProjectModules(updatedAllProject);

        if (onDataChange) {
            onDataChange(updatedBatchRun, updatedAllProject);
        }
    };

    // 更新测试人员姓名
    const handleTesterNameChange = (id: number, name: string) => {
        const updatedBatchRun = batchRunModules.map(item =>
            item.id === id ? { ...item, testerName: name } : item
        );

        const updatedAllProject = allProjectModules.map(item =>
            item.id === id ? { ...item, testerName: name } : item
        );

        setBatchRunModules(updatedBatchRun);
        setAllProjectModules(updatedAllProject);

        if (onDataChange) {
            onDataChange(updatedBatchRun, updatedAllProject);
        }
    };

    // 更新手动勾选状态
    const handleManualCheckboxSelect = (id: number) => {
        const updatedBatchRun = batchRunModules.map(item =>
            item.id === id ? { ...item, isManualSelected: !item.isManualSelected } : item
        );

        const updatedAllProject = allProjectModules.map(item =>
            item.id === id ? { ...item, isManualSelected: !item.isManualSelected } : item
        );

        setBatchRunModules(updatedBatchRun);
        setAllProjectModules(updatedAllProject);

        if (onDataChange) {
            onDataChange(updatedBatchRun, updatedAllProject);
        }
    };

    // 点击计数区域时打开Modal
    const handleCountClick = (item: TestCaseItem) => {
        setSelectedModule(item);
        setModalVisible(true);

        // 设置表格加载状态
        setTableLoading(true);

        // 根据模块名称生成模拟的测试用例数据
        const testCaseCount = item.count;
        const mockData = Array.from({ length: Math.min(testCaseCount, 100) }, (_, index) => ({
            key: index + 1,
            testCaseId: `TC-${item.moduleId?.slice(-4) || '0000'}-${(index + 1).toString().padStart(3, '0')}`,
            testCaseName: `${item.name} - Test Case ${index + 1}`,
            testSteps: `Step 1, Step 2, Step 3`,
            module: item.name,
            priority: ['High', 'Medium', 'Low'][index % 3],
            status: ['Passed', 'Failed', 'Pending', 'Blocked'][index % 4],
            testDate: dayjs().subtract(index, 'day').format('YYYY-MM-DD'),
        }));

        setTimeout(() => {
            setTableData(mockData);
            setPagination({ ...pagination, total: mockData.length });
            setTableLoading(false);
        }, 500);
    };

    const handleTableChange = (newPagination: any) => {
        setPagination(newPagination);
    };

    // 处理查询条件变化
    const handleSearchChange = (field: string, value: any) => {
        setSearchParams(prev => ({
            ...prev,
            [field]: value
        }));
    };

    // 处理搜索
    const handleSearch = () => {
        setTableLoading(true);
        console.log('Search params:', searchParams);
        setTimeout(() => {
            setTableLoading(false);
        }, 500);
    };

    // 重置搜索条件
    const handleReset = () => {
        setSearchParams({
            testCaseId: '',
            testCaseName: '',
            testSteps: '',
            module: 'All',
            priority: 'All',
            status: 'All',
            dateRange: null,
        });
    };

    return (
        <div className="containter">
            <h2>Choose test cases</h2>
            <div className="step-content">
                <Card className="step-card">

                    {/* BatchRunModules 部分 - 如果有的话 */}
                    {batchRunModules.length > 0 && (
                        <div style={{ marginBottom: '24px' }}>
                            {/* <h3 style={{
                                color: '#52c41a',
                                paddingBottom: '8px',
                                marginBottom: '16px',
                                borderBottom: '2px solid #52c41a'
                            }}>
                                Selected in Batch Run ({batchRunModules.length})
                            </h3> */}
                            <div className="test-cases-grid">
                                {batchRunModules.map((item) => (
                                    <div key={item.id} className={`test-case-item ${item.isSelected ? 'selected' : ''}`}>
                                        <div className="item-top">
                                            <div className="item-col checkbox-col">
                                                <div
                                                    className={`circle-checkbox ${item.isSelected ? 'selected' : ''}`}
                                                    onClick={() => handleItemSelect(item.id)}
                                                    style={{
                                                        backgroundColor: item.isSelected ? '#52c41a' : '#f0f0f0',
                                                        cursor: 'pointer'
                                                    }}
                                                >
                                                    {item.isSelected && (
                                                        <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                                                            <path d="M10 3L4.5 8.5L2 6" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                                                        </svg>
                                                    )}
                                                </div>
                                            </div>

                                            <div className="item-col name-col">
                                                <div className="item-name">
                                                    {item.name}
                                                    <span style={{
                                                        marginLeft: '8px',
                                                        fontSize: '12px',
                                                        backgroundColor: '#52c41a',
                                                        color: 'white',
                                                        padding: '2px 6px',
                                                        borderRadius: '10px'
                                                    }}>
                                                        Selected
                                                    </span>
                                                </div>
                                                <div className="role-with-dot">
                                                    <span className="green-dot" style={{ backgroundColor: '#52c41a' }}></span>
                                                    <span className="role-text">{item.role}</span>
                                                </div>
                                                <div className="for-text">For Testing Engineer</div>
                                            </div>

                                            <div
                                                className="item-col count-col"
                                                onClick={() => handleCountClick(item)}
                                                style={{ cursor: 'pointer' }}
                                            >
                                                <div className="count-box">
                                                    <div className="count-number">{item.count}</div>
                                                    <div className="count-description">{item.description}</div>
                                                </div>
                                            </div>
                                        </div>

                                        <div className='item-add'>
                                            <div className="manual-checkbox-wrapper">
                                                <div
                                                    className={`manual-checkbox ${item.isManualSelected ? 'selected' : ''}`}
                                                    onClick={() => handleManualCheckboxSelect(item.id)}
                                                >
                                                    {item.isManualSelected && (
                                                        <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                                                            <path d="M10 3L4.5 8.5L2 6" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                                                        </svg>
                                                    )}
                                                </div>
                                                Add Manual Test Cases
                                            </div>
                                        </div>

                                        <div className="item-bottom">
                                            <div className="user-input-section">
                                                <div className="input-icon-container">
                                                    <div className="icon-container">
                                                        <UserOutlined className="user-icon" />
                                                    </div>
                                                    <div className="input-container">
                                                        <Input
                                                            className="tester-input"
                                                            value={item.testerName || ''}
                                                            onChange={(e) => handleTesterNameChange(item.id, e.target.value)}
                                                            placeholder="Enter tester name"
                                                        />
                                                    </div>
                                                </div>
                                            </div>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}

                    {/* AllProjectModules 部分 */}
                    {allProjectModules.length > 0 && (
                        <div>
                            <div className="test-cases-grid">
                                {allProjectModules.map((item) => (
                                    <div key={item.id} className={`test-case-item ${item.isSelected ? 'selected' : ''}`}>
                                        <div className="item-top">
                                            <div className="item-col checkbox-col">
                                                <div
                                                    className={`circle-checkbox ${item.isSelected ? 'selected' : ''}`}
                                                    onClick={() => handleItemSelect(item.id)}
                                                    style={{
                                                        backgroundColor: item.isSelected ? '#52c41a' : '#f0f0f0',
                                                        cursor: 'pointer'
                                                    }}
                                                >
                                                    {item.isSelected && (
                                                        <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                                                            <path d="M10 3L4.5 8.5L2 6" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                                                        </svg>
                                                    )}
                                                </div>
                                            </div>

                                            <div className="item-col name-col">
                                                <div className="item-name">{item.name}</div>
                                                <div className="role-with-dot">
                                                    <span className="green-dot"></span>
                                                    <span className="role-text">{item.role}</span>
                                                </div>
                                                <div className="for-text">For Testing Engineer</div>
                                            </div>

                                            <div
                                                className="item-col count-col"
                                                onClick={() => handleCountClick(item)}
                                                style={{ cursor: 'pointer' }}
                                            >
                                                <div className="count-box">
                                                    <div className="count-number">{item.count}</div>
                                                    <div className="count-description">{item.description}</div>
                                                </div>
                                            </div>
                                        </div>

                                        <div className='item-add'>
                                            <div className="manual-checkbox-wrapper">
                                                <div
                                                    className={`manual-checkbox ${item.isManualSelected ? 'selected' : ''}`}
                                                    onClick={() => handleManualCheckboxSelect(item.id)}
                                                >
                                                    {item.isManualSelected && (
                                                        <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                                                            <path d="M10 3L4.5 8.5L2 6" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                                                        </svg>
                                                    )}
                                                </div>
                                                Add Manual Test Cases
                                            </div>
                                        </div>

                                        <div className="item-bottom">
                                            <div className="user-input-section">
                                                <div className="input-icon-container">
                                                    <div className="icon-container">
                                                        <UserOutlined className="user-icon" />
                                                    </div>
                                                    <div className="input-container">
                                                        <Input
                                                            className="tester-input"
                                                            value={item.testerName || ''}
                                                            onChange={(e) => handleTesterNameChange(item.id, e.target.value)}
                                                            placeholder="Enter tester name"
                                                        />
                                                    </div>
                                                </div>
                                            </div>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}
                </Card>

                {/* Modal 弹窗 */}
                <Modal
                    title={<div style={{ fontSize: '20px', fontWeight: 'bold' }}>
                        {selectedModule?.name} ({selectedModule?.count || 0} locked test cases)
                    </div>}
                    open={modalVisible}
                    onCancel={() => setModalVisible(false)}
                    footer={null}
                    width='90%'
                    style={{ top: 20 }}
                >
                    {/* 搜索条件区域 - 保持不变 */}
                    <div className={styles.searchForm} style={{
                        marginBottom: '20px',
                        padding: '20px',
                        backgroundColor: '#f8f9fa',
                        borderRadius: '8px'
                    }}>
                        <div style={{
                            display: 'grid',
                            gridTemplateColumns: 'repeat(7, 1fr)',
                            gap: '16px',
                            alignItems: 'center'
                        }}>
                            {/* Test Case ID */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Test Case ID
                                </div>
                                <Input
                                    placeholder="Please input"
                                    value={searchParams.testCaseId}
                                    onChange={(e) => handleSearchChange('testCaseId', e.target.value)}
                                    style={{ width: '100%' }}
                                />
                            </div>

                            {/* Test Case Name */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Test Case Name
                                </div>
                                <Input
                                    placeholder="Please input"
                                    value={searchParams.testCaseName}
                                    onChange={(e) => handleSearchChange('testCaseName', e.target.value)}
                                    style={{ width: '100%' }}
                                />
                            </div>

                            {/* Test Steps */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Test Steps
                                </div>
                                <Input
                                    placeholder="Please input"
                                    value={searchParams.testSteps}
                                    onChange={(e) => handleSearchChange('testSteps', e.target.value)}
                                    style={{ width: '100%' }}
                                />
                            </div>

                            {/* Module - 这里显示当前模块名称 */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Module
                                </div>
                                <Input
                                    value={selectedModule?.name || ''}
                                    disabled
                                    style={{ width: '100%', backgroundColor: '#f5f5f5' }}
                                />
                            </div>

                            {/* Priority */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Priority
                                </div>
                                <Select
                                    value={searchParams.priority}
                                    onChange={(value) => handleSearchChange('priority', value)}
                                    style={{ width: '100%' }}
                                >
                                    <Option value="All">All</Option>
                                    <Option value="High">High</Option>
                                    <Option value="Medium">Medium</Option>
                                    <Option value="Low">Low</Option>
                                </Select>
                            </div>

                            {/* Status */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Status
                                </div>
                                <Select
                                    value={searchParams.status}
                                    onChange={(value) => handleSearchChange('status', value)}
                                    style={{ width: '100%' }}
                                >
                                    <Option value="All">All</Option>
                                    <Option value="Passed">Passed</Option>
                                    <Option value="Failed">Failed</Option>
                                    <Option value="Pending">Pending</Option>
                                    <Option value="Blocked">Blocked</Option>
                                </Select>
                            </div>

                            {/* Test Date */}
                            <div>
                                <div style={{
                                    fontSize: '12px',
                                    color: '#666',
                                    marginBottom: '4px',
                                    fontWeight: 'normal'
                                }}>
                                    Test Date
                                </div>
                                <RangePicker
                                    onChange={(dates) => handleSearchChange('dateRange', dates)}
                                    style={{ width: '100%' }}
                                />
                            </div>
                        </div>

                        {/* 按钮区域 */}
                        <div
                            className={styles.searchBtns}
                            style={{
                                display: 'flex',
                                justifyContent: 'flex-end',
                                gap: '8px',
                                marginTop: '16px'
                            }}>
                            <Button
                                onClick={handleReset}
                                style={{ width: '100px' }}
                            >
                                Reset
                            </Button>
                            <CommonButton
                                onClick={handleSearch}
                                style={{
                                    width: '100px'
                                }}
                            >
                                Search
                            </CommonButton>
                        </div>
                    </div>

                    <div className={styles.btns}>
                        <div className={styles.cancleBtn} onClick={() => setModalVisible(false)}>cancel</div>
                    </div>

                    <div className={styles.modalContent}>
                        <div className={styles.tableContainer}>
                            <Table
                                columns={columns}
                                dataSource={tableData}
                                loading={tableLoading}
                                pagination={{
                                    ...pagination,
                                    showSizeChanger: true,
                                    showQuickJumper: true,
                                    showTotal: (total) => (
                                        <span style={{ fontWeight: 'normal' }}>
                                            Total {total}
                                        </span>
                                    ),
                                    pageSizeOptions: ['10', '20', '50', '100'],
                                    position: ['bottomLeft'],
                                }}
                                onChange={handleTableChange}
                                scroll={{ x: 'max-content' }}
                                rowClassName={styles.tableRow}
                            />
                        </div>
                    </div>
                </Modal>
            </div>
        </div >
    );
});

export default ChooseTestCasesStep;