import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import {
    Button, Typography, Dropdown,
    Space, Table, Divider, Alert, Flex, Modal, Form, Input, message, Spin
} from 'antd';

import {
    FolderOutlined,
    DownOutlined,
    PlusOutlined,
    PlayCircleOutlined,
    PlusCircleOutlined,
    DeleteOutlined,
    LockOutlined,
    UnlockOutlined,
    SyncOutlined,
    ExclamationCircleFilled,
    SettingOutlined,
    SearchOutlined,
} from '@ant-design/icons';
import styles from './index.module.less';
import back from '@/assets/icon/back.png';
import CustomModal from '@/components/CustomModal/CustomModal';
import {
    getTestcaseDetail,
    GetAllGroupList,
    GetTestStepsWithParameter,
    DeleteTestGroup,
    CreateOrUpdateGroup,
    CreateOrUpdateCaseMapping,
    GetCaseMappingList,
    DeleteCaseMapping,
    BatchCreateCaseMapping
} from '@/api/projectApi';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import { useSearchParams, useNavigate, useLocation } from 'react-router-dom';
import { resolveSelectedEnvironment } from '@/utils/environment';
import { buildCaseDetailUrl, getProjectIdFromUrlOrStorage, ROUTE_PARAM_KEYS } from '@/utils/routeContext';

const { Text } = Typography;

// 定义测试用例详情数据类型
interface TestCaseDetail {
    LongId: number;
    Id: string;
    ProjectId: string;
    AccountId: string | null;
    LibraryId: string;
    FileUploadId: string;
    TestId: string;
    TestName: string;
    TestCaseDetail: string;
    Module: string;
    Priority: number;
    Status: string;
    ExpectedResult: string;
    ActualResult: string | null;
    RunResult: number;
    RunStatus: number;
    PostResult: string | null;
    RunGuid: string;
    IsLockQuery: boolean;
    MD5: string;
    IsMonitor: boolean;
    StartRunTime: string;
    EndRunTime: string;
    AssociateTestSuite: string;
    SuiteName: string | null;
    Tag: string;
    TestPhase: string;
    TestStepComplete: string;
    BrckingChangeId: string | null;
    MapType: string | null;
    Preconditions: string;
    Effect: string | null;
    Role: string;
    EnvironmentId: string | null;
    EnvironmentName: string | null;
    CasetempId: string | null;
    OptimizeBatchLogId: string | null;
    CaseArchiveId: string;
    BaseModifyTime: string;
    IsAutomation: number;
    NewCreate: number;
}

// 定义测试步骤数据类型
interface TestStep {
    step_no: number;
    action: string;
    expectation: string;
    parameter: string;
    mcptool: string | null;
}

// 定义表格数据接口
// interface TableDataResponse {
//     Total: number;
//     Data: TestStep[];
//     Tag: number;
//     Message: string | null;
//     Description: string | null;
// }

// 定义组项属性类型
interface GroupItemProps {
    id: string;
    name: string;
    caseName: string;
    status: string;
    statusValue: number;
    isLocked: boolean;
    total: number;
    stepCount?: number;
    active: boolean;
    onClick: () => void;
    onDelete: () => void;
    onSettingClick?: (e: React.MouseEvent, id: string, name: string) => void;
    onNumberChange?: (id: string, value: number) => void;
    onNavigate?: (id: string) => void;
    /** 点击蓝色 case 名称区域：跳转 Suite 详情（与 TestSuite 列表一致） */
    onCaseNameClick?: (e: React.MouseEvent) => void;
}

// 定义组测试用例项类型
interface GroupTestCaseItem {
    mappingId: string;
    testCase: TestCaseDetail;
}

// 左侧组列表项组件
const GroupItem: React.FC<GroupItemProps> = ({
    id,
    // name,
    caseName,
    status,
    statusValue,
    isLocked,
    stepCount = 0,
    active,
    onClick,
    onDelete,
    onNumberChange,
    onCaseNameClick
}) => {
    // 高亮样式
    const activeStyle = active ? {
        background: '#F0F8FF',
        border: '2px solid #0D52D6',
        boxSizing: 'border-box' as const,
    } : {
        border: '1px solid #E5E5E5',
    };

    const getStatusClass = () => {
        switch (statusValue) {
            case 0:
                return 'Pending';
            case 1:
                return 'Pass';
            case 2:
                return 'Fail';
            default:
                return 'Pending';
        }
    };

    const [inputValue, setInputValue] = useState<string>(String(stepCount || ''));

    useEffect(() => {
        setInputValue(String(stepCount || ''));
    }, [stepCount]);

    const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
        const value = e.target.value;
        if (value === '' || /^\d+$/.test(value)) {
            setInputValue(value);
        }
    };

    const handleInputClick = (e: React.MouseEvent) => {
        e.stopPropagation();
    };

    const handleBlur = (e: React.FocusEvent<HTMLInputElement>) => {
        e.target.style.borderColor = '#d9d9d9';
        e.target.style.boxShadow = 'none';

        let finalValue = inputValue === '' ? '0' : inputValue;
        setInputValue(finalValue);

        if (onNumberChange) {
            onNumberChange(id, parseInt(finalValue, 10));
        }
    };

    const handleItemClick = () => {
        // if (onNavigate) {
        //     onNavigate(id);
        // }
        onClick();
    };

    return (
        <div
            onClick={handleItemClick}
            style={{
                padding: '12px 16px',
                cursor: 'pointer',
                transition: 'all 0.2s',
                borderBottom: 'none',
                borderRadius: '4px',
                marginBottom: '8px',
                ...activeStyle
            }}
        >
            <div style={{ marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '8px', justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flex: 1 }}>
                    <Text strong style={{ fontSize: '16px' }}>Execution Sequence</Text>
                    <input
                        type="text"
                        value={inputValue}
                        onChange={handleInputChange}
                        onClick={handleInputClick}
                        onBlur={handleBlur}
                        style={{
                            width: '40px',
                            height: '40px',
                            border: '1px solid #d9d9d9',
                            borderRadius: '4px',
                            textAlign: 'center',
                            fontSize: '14px',
                            fontWeight: '500',
                            color: '#2F3133',
                            backgroundColor: '#fff',
                            outline: 'none',
                            transition: 'all 0.2s',
                            cursor: 'text',
                            padding: '0'
                        }}
                        onFocus={(e) => {
                            e.target.style.borderColor = '#0D52D6';
                            e.target.style.boxShadow = '0 0 0 2px rgba(13, 82, 214, 0.1)';
                        }}
                        placeholder="0"
                    />
                </div>
            </div>

            <div style={{ marginBottom: '6px' }}>
                <Text
                    style={{
                        fontSize: '14px',
                        color: '#006BD3',
                        cursor: onCaseNameClick ? 'pointer' : 'default',
                    }}
                    onClick={(e) => {
                        e.stopPropagation();
                        onCaseNameClick?.(e);
                    }}
                >
                    {caseName}
                </Text>
            </div>

            <div className={styles.groupItemStatus}>
                <div className={`${styles.runResult} ${styles[getStatusClass()]}`}>
                    {status}
                </div>
                {isLocked ? (
                    <div style={{ display: "inline-block", borderRadius: '12px', background: '#F4F4F4', padding: '5px' }}>
                        <span style={{ color: '#7B7B7B', fontSize: '12px' }}>
                            <LockOutlined style={{ color: '#8c8c8c', fontSize: '12px' }} /> Locked Script
                        </span>
                    </div>
                ) : (
                    <div style={{ display: "inline-block", borderRadius: '12px', background: '#F4F4F4', padding: '5px' }}>
                        <span style={{ color: '#7B7B7B', fontSize: '12px' }}>
                            <UnlockOutlined style={{ color: '#8c8c8c', fontSize: '12px' }} /> Unlocked Script
                        </span>
                    </div>
                )}
            </div>

            <Flex justify="space-between" align="center">
                <Text type="secondary" style={{ fontSize: '12px' }}>
                </Text>
                <Button
                    type="text"
                    icon={<DeleteOutlined />}
                    size="small"
                    onClick={(e) => {
                        e.stopPropagation();
                        onDelete();
                    }}
                    style={{ color: '#006BD3' }}
                />
            </Flex>
        </div>
    );
};

const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    if (projectString) {
        const project = JSON.parse(projectString);
        return project.Id || project.id || project;
    }
    return null;
};

const GroupPage: React.FC = () => {
    const [searchParams] = useSearchParams();
    const navigate = useNavigate();
    const location = useLocation();
    const testCaseId = searchParams.get('testCaseId');
    const suiteId = searchParams.get(ROUTE_PARAM_KEYS.suiteId) || '';
    const projectId = getProjectIdFromUrlOrStorage(searchParams);
    const routeEnvironmentId = searchParams.get(ROUTE_PARAM_KEYS.environmentId) || '';
    const preselectGroupId = (location.state as any)?.preselectGroupId as string | undefined;
    const preselectGroupName = (location.state as any)?.preselectGroupName as string | undefined;

    const [testSteps, setTestSteps] = useState<TestStep[]>([]);
    const [stepsLoading, setStepsLoading] = useState(false);
    const [activeGroup, setActiveGroup] = useState<string>('');
    const [deleteModalVisible, setDeleteModalVisible] = useState(false);
    const [deleteLoading, setDeleteLoading] = useState(false);
    const [groupModalVisible, setGroupModalVisible] = useState(false);
    const [modalLoading, setModalLoading] = useState(false);
    const [editingGroup, setEditingGroup] = useState<{ id: string; name: string } | null>(null);
    const [searchText, setSearchText] = useState('');
    const [form] = Form.useForm();

    const [groupTestCases, setGroupTestCases] = useState<GroupTestCaseItem[]>([]);
    const [leftLoading, setLeftLoading] = useState(false);

    const [headerGroupList, setHeaderGroupList] = useState<any[]>([]);
    const [headerGroupsLoading, setHeaderGroupsLoading] = useState(false);
    const [selectedHeaderGroup, setSelectedHeaderGroup] = useState<any>(null);
    const [dropdownVisible, setDropdownVisible] = useState(false);
    const dropdownRef = useRef<HTMLDivElement>(null);

    const [sortOrders, setSortOrders] = useState<Record<string, number>>({});
    const [environmentId, setEnvironmentId] = useState<string>('');
    // 新增：当前选中的测试用例ID，用于请求表格数据
    const [currentSelectedTestCaseId, setCurrentSelectedTestCaseId] = useState<string>('');
    const currentSelectedTestCaseIdRef = useRef<string>('');

    useEffect(() => {
        currentSelectedTestCaseIdRef.current = currentSelectedTestCaseId;
    }, [currentSelectedTestCaseId]);

    interface StepDataType {
        key: string;
        step: React.ReactNode;
        action: string;
        expectation: string;
        parameter: string;
    }

    // 修改表格列配置
    const columns: any[] = [
        {
            title: 'Test Step',
            dataIndex: 'action',
            key: 'action',
            width: 200,
            render: (text: string) => text,
        },
        {
            title: 'Parameters',
            dataIndex: 'parameter',
            key: 'parameter',
            width: 220,
        },
        {
            title: 'Expectation',
            dataIndex: 'expectation',
            key: 'expectation',
            width: 220,
        },
    ];

    const getStatusText = (runResult: number): string => {
        // Align with Suite list "Run result"
        switch (runResult) {
            case 0:
                return 'Pending';
            case 1:
                return 'Pass';
            case 2:
                return 'Fail';
            default:
                return 'Pending';
        }
    };

    useEffect(() => {
        let mounted = true;

        const initializeEnvironment = async () => {
            try {
                const resolvedEnvironment = await resolveSelectedEnvironment(projectId || getSelectedProject(), routeEnvironmentId);
                if (mounted) {
                    setEnvironmentId(resolvedEnvironment?.id || '');
                }
            } catch (error) {
                console.error('Failed to initialize environment:', error);
                if (mounted) {
                    setEnvironmentId('');
                }
            }
        };

        initializeEnvironment();

        return () => {
            mounted = false;
        };
    }, [projectId, routeEnvironmentId]);

    // 新增：请求表格数据的方法
    const fetchTestStepsData = useCallback(async (caseId: string) => {
        if (!caseId || !environmentId) {
            console.log('缺少必要参数');
            return;
        }

        setStepsLoading(true);
        try {
            const response = await GetTestStepsWithParameter({
                caseId: caseId,
                environmentId
            });

            if (response.data?.Tag === 1 && response.data?.Data) {
                setTestSteps(response.data.Data);
            } else {
                console.error('获取测试步骤失败:', response.data?.Message);
                setTestSteps([]);
            }
        } catch (error) {
            console.error('获取测试步骤失败:', error);
            setTestSteps([]);
        } finally {
            setStepsLoading(false);
        }
    }, [environmentId]);

    const fetchGroupTestCases = useCallback(async (testGroupId: string) => {
        if (!environmentId) {
            console.warn('Environment ID missing...');
            setGroupTestCases([]);
            return;
        }

        setLeftLoading(true);
        try {
            const mappingRes = await GetCaseMappingList({ testGroupId });
            if (mappingRes.data?.Tag !== 1 || !mappingRes.data.Data) {
                console.error('Failed to get case mapping list:', mappingRes.data?.Message);
                setGroupTestCases([]);
                return;
            }

            const mappings = mappingRes.data.Data;
            const testcaseIds = mappings.map((m: any) => m.TestcaseId);

            if (testcaseIds.length === 0) {
                setGroupTestCases([]);
                setSortOrders({});
                return;
            }

            const detailPromises = testcaseIds.map((id: string) =>
                getTestcaseDetail({
                    TestCaseId: id,
                    environmentId
                }).catch(err => {
                    console.error(`Failed to fetch testcase ${id}:`, err);
                    return null;
                })
            );

            const results = await Promise.all(detailPromises);
            const validItems: GroupTestCaseItem[] = [];
            const newSortOrders: Record<string, number> = {};

            for (let i = 0; i < mappings.length; i++) {
                const mapping = mappings[i];
                const res = results[i];

                if (res?.data?.Tag === 1 && res.data.Data) {
                    const testCase = res.data.Data as TestCaseDetail;
                    validItems.push({
                        mappingId: mapping.Id,
                        testCase: testCase
                    });
                    newSortOrders[testCase.Id] = mapping.SortOrder ?? 0;
                }
            }

            setGroupTestCases(validItems);
            setSortOrders(newSortOrders);

            // 如果有测试用例且没有选中的，自动选中第一个并请求其表格数据
            if (validItems.length > 0 && !currentSelectedTestCaseIdRef.current) {
                const firstTestCaseId = validItems[0].testCase.Id;
                setActiveGroup(firstTestCaseId);
                setCurrentSelectedTestCaseId(firstTestCaseId);
                await fetchTestStepsData(firstTestCaseId);
            }
        } catch (error) {
            console.error('Error fetching group test cases:', error);
            message.error('Failed to load group test cases');
            setGroupTestCases([]);
            setSortOrders({});
        } finally {
            setLeftLoading(false);
        }
    }, [environmentId, fetchTestStepsData]);

    // const handleNavigateToDetail = (itemId: string) => {
    //     const currentParams = new URLSearchParams();
    //     currentParams.set('itemId', itemId);
    //     console.log('currentParams:===', itemId);
    //     navigate(`/testSuite?caseId=${itemId}&groupId=${selectedHeaderGroup?.id || ''}`);
    //     console.log('Navigating to detail with itemId:', itemId);
    // };

    const fetchHeaderGroupList = useCallback(async (autoSelectFirst = true) => {
        const projectId = getSelectedProject();
        if (!projectId) {
            console.log('未找到项目ID');
            return;
        }

        setHeaderGroupsLoading(true);
        try {
            const response = await GetAllGroupList({
                projectId: projectId,
                status: 1
            });

            if (response.data?.Tag === 1 && response.data?.Data) {
                const groups = response.data.Data.map((group: any) => ({
                    id: group.Id,
                    name: group.Groupname,
                    groupDesc: group.GroupDesc,
                    status: group.Status
                }));

                setHeaderGroupList(groups);

                if (autoSelectFirst) {
                    if (groups.length > 0) {
                        setSelectedHeaderGroup(groups[0]);
                    } else {
                        setSelectedHeaderGroup(null);
                    }
                }
            } else {
                console.error('获取组列表失败:', response.data?.Message);
                setHeaderGroupList([]);
                if (autoSelectFirst) setSelectedHeaderGroup(null);
            }
        } catch (error) {
            console.error('获取组列表失败:', error);
            setHeaderGroupList([]);
            if (autoSelectFirst) setSelectedHeaderGroup(null);
        } finally {
            setHeaderGroupsLoading(false);
        }
    }, []);

    const parseStepsToTableData = (steps: TestStep[]): StepDataType[] => {
        if (!steps || steps.length === 0) return [];

        return steps.map((step, index) => ({
            key: String(step.step_no || index + 1),
            step: (
                <>
                    <Text strong>Step {step.step_no || index + 1}</Text>
                    <br />
                    <Text type="secondary">{step.action}</Text>
                </>
            ),
            action: step.action || '',
            expectation: step.expectation || '',
            parameter: step.parameter || '',
        }));
    };

    useEffect(() => {
        fetchHeaderGroupList(!preselectGroupId);
    }, [fetchHeaderGroupList]);

    useEffect(() => {
        if (!preselectGroupId) return;
        const target = headerGroupList.find((g) => g.id === preselectGroupId);
        if (target) {
            setSelectedHeaderGroup(target);
        } else if (preselectGroupName) {
            const targetByName = headerGroupList.find((g) => g.name === preselectGroupName);
            if (targetByName) setSelectedHeaderGroup(targetByName);
        }
    }, [preselectGroupId, preselectGroupName, headerGroupList]);

    useEffect(() => {
        if (selectedHeaderGroup && environmentId) {
            // 切换 Group 时需要刷新右侧 steps：清空旧选中与旧数据
            setActiveGroup('');
            setCurrentSelectedTestCaseId('');
            setTestSteps([]);
            fetchGroupTestCases(selectedHeaderGroup.id);
        } else {
            setGroupTestCases([]);
            setActiveGroup('');
            setCurrentSelectedTestCaseId('');
            setTestSteps([]);
        }
    }, [selectedHeaderGroup, environmentId, fetchGroupTestCases]);

    // 修改：处理左侧列表项点击，同时请求表格数据
    const handleGroupItemClick = useCallback((testCaseId: string) => {
        setActiveGroup(testCaseId);
        setCurrentSelectedTestCaseId(testCaseId);
        fetchTestStepsData(testCaseId);
    }, [fetchTestStepsData]);

    /** 与 TestSuite 列表进入详情一致：/suite/Detail/:id?suiteId=... */
    const handleNavigateToSuiteDetail = useCallback(
        (testCaseId: string) => {
            navigate(buildCaseDetailUrl({
                caseId: testCaseId,
                projectId,
                suiteId,
                environmentId,
            }));
        },
        [environmentId, projectId, suiteId, navigate]
    );

    const handleBtnDelete = () => {
        if (!selectedHeaderGroup) {
            message.warning('Please select a group to delete');
            return;
        }
        setDeleteModalVisible(true);
    };

    const handleDeleteConfirm = async () => {
        if (!selectedHeaderGroup) {
            message.error('No group selected for deletion');
            setDeleteModalVisible(false);
            return;
        }

        setDeleteLoading(true);
        try {
            const response = await DeleteTestGroup({
                id: selectedHeaderGroup.id
            });

            if (response.data?.Tag === 1) {
                message.success('Group deleted successfully');
                await fetchHeaderGroupList(true);
                setDeleteModalVisible(false);
            } else {
                message.error(response.data?.Message || 'Failed to delete group');
            }
        } catch (error) {
            console.error('Delete group error:', error);
            message.error('Failed to delete group, please try again');
        } finally {
            setDeleteLoading(false);
        }
    };

    const handleDeleteCaseFromGroup = async (mappingId: string) => {
        if (!selectedHeaderGroup) {
            message.warning('No group selected');
            return;
        }

        try {
            const response = await DeleteCaseMapping({ ids: mappingId });
            if (response.data?.Tag === 1) {
                message.success('Test case removed from group successfully');
                await fetchGroupTestCases(selectedHeaderGroup.id);
            } else {
                message.error(response.data?.Message || 'Failed to remove test case from group');
            }
        } catch (error) {
            console.error('Delete case mapping error:', error);
            message.error('Failed to remove test case, please try again');
        }
    };

    const handleSaveConfiguration = async () => {
        if (!selectedHeaderGroup) {
            message.warning('Please select a group first');
            return;
        }

        if (groupTestCases.length === 0) {
            message.warning('No test cases to save');
            return;
        }

        const payload = groupTestCases.map((item) => ({
            id: item.mappingId,
            token: '',
            baseCreateTime: new Date().toISOString(),
            baseCreatorId: 0,
            baseVersion: 0,
            baseModifyTime: new Date().toISOString(),
            baseModifierId: 0,
            baseIsDelete: 0,
            testGroupId: selectedHeaderGroup.id,
            testcaseId: item.testCase.Id,
            sortOrder: sortOrders[item.testCase.Id] ?? 0,
            status: 0
        }));

        try {
            const response = await BatchCreateCaseMapping(payload);
            if (response.data?.Tag === 1) {
                message.success('Configuration saved successfully');
            } else {
                message.error(response.data?.Message || 'Failed to save configuration');
            }
        } catch (error) {
            console.error('Save configuration error:', error);
            message.error('Failed to save configuration, please try again');
        }
    };

    const handleCloseDeleteModal = () => {
        setDeleteModalVisible(false);
        setDeleteLoading(false);
    };

    const handleOpenCreateModal = () => {
        setEditingGroup(null);
        form.resetFields();
        setGroupModalVisible(true);
        setDropdownVisible(false);
    };

    const handleOpenEditModal = (groupId: string, groupName: string) => {
        setEditingGroup({ id: groupId, name: groupName });
        form.setFieldsValue({ groupName: groupName });
        setGroupModalVisible(true);
        setDropdownVisible(false);
    };

    const handleCloseGroupModal = () => {
        setGroupModalVisible(false);
        setModalLoading(false);
        setEditingGroup(null);
        form.resetFields();
    };

    const handleSubmitGroup = async () => {
        try {
            const values = await form.validateFields();
            setModalLoading(true);

            const projectId = getSelectedProject();
            if (!projectId) {
                message.error('未找到项目ID');
                setModalLoading(false);
                return;
            }

            if (!environmentId) {
                message.error('未找到环境ID');
                setModalLoading(false);
                return;
            }

            const requestParams: any = {
                projectId: projectId,
                environmentId,
                groupname: values.groupName
            };

            if (editingGroup) {
                requestParams.id = editingGroup.id;
            }

            const response = await CreateOrUpdateGroup(requestParams);

            if (response.data?.Tag === 1) {
                const successMessage = editingGroup ? '编辑组成功' : '创建组成功';
                message.success(successMessage);
                await fetchHeaderGroupList();
                if (editingGroup && selectedHeaderGroup?.id === editingGroup.id) {
                    setSelectedHeaderGroup({
                        ...selectedHeaderGroup,
                        name: values.groupName
                    });
                }
                setGroupModalVisible(false);
            } else {
                message.error(response.data?.Message || (editingGroup ? '编辑组失败' : '创建组失败'));
            }
        } catch (error) {
            console.log('表单验证失败:', error);
        } finally {
            setModalLoading(false);
            setEditingGroup(null);
            form.resetFields();
        }
    };

    const handleSettingClick = (e: React.MouseEvent, groupId: string, groupName: string) => {
        e.stopPropagation();
        handleOpenEditModal(groupId, groupName);
    };

    const handleSelectGroup = (group: any) => {
        setSelectedHeaderGroup(group);
        setSearchText('');
        setDropdownVisible(false);
        console.log('Selected group:', group);
    };

    const handleRefreshParameters = async () => {
        if (currentSelectedTestCaseId) {
            await fetchTestStepsData(currentSelectedTestCaseId);
            message.success('参数刷新成功');
        } else {
            message.warning('Please select a test case first');
        }
    };

    const currentStepsData = (): StepDataType[] => {
        return parseStepsToTableData(testSteps);
    };

    const isCurrentTestCaseAlreadyInGroup = useMemo(
        () =>
            Boolean(
                testCaseId &&
                groupTestCases.some((item) => item.testCase.Id === testCaseId)
            ),
        [testCaseId, groupTestCases]
    );

    const handleAddTestCaseToGroup = async () => {
        if (!selectedHeaderGroup) {
            message.warning('Please select a group first');
            return;
        }

        if (!testCaseId) {
            message.error('Test case ID is missing');
            return;
        }

        if (isCurrentTestCaseAlreadyInGroup) {
            message.warning('This test case is already in the current group');
            return;
        }

        // 顺序值：在现有组内顺序基础上自动追加（max(SortOrder) + 1；组为空则从 0 开始）
        const sortValues = Object.values(sortOrders).filter(
            (v) => typeof v === 'number' && !Number.isNaN(v)
        );
        const nextSortOrder =
            sortValues.length === 0 ? 0 : Math.max(...sortValues) + 1;

        try {
            const response = await CreateOrUpdateCaseMapping({
                testGroupId: selectedHeaderGroup.id,
                testcaseId: testCaseId,
                sortOrder: nextSortOrder,
                status: 0
            });

            if (response.data?.Tag === 1) {
                message.success('Test case added to group successfully');
                await fetchGroupTestCases(selectedHeaderGroup.id);
            } else {
                message.error(response.data?.Message || 'Failed to add test case to group');
            }
        } catch (error) {
            console.error('Add test case to group error:', error);
            message.error('Failed to add test case to group, please try again');
        }
    };

    // 新增：处理 Group Detail 按钮点击，跳转到 testSuite 页面
    const handleGroupDetailClick = () => {
        if (selectedHeaderGroup) {
            const testCaseIds = groupTestCases
                .map(item => item?.testCase?.Id)
                .filter((id): id is string => Boolean(id));
            navigate(`/testSuite?groupId=${selectedHeaderGroup.id}`, {
                state: {
                    groupId: selectedHeaderGroup.id,
                    groupName: selectedHeaderGroup.name,
                    testCaseIds
                }
            });
        } else {
            message.warning('Please select a group first');
        }
    };

    const goBack = () => {
        navigate(-1);
    }

    const renderDropdownMenu = () => {
        if (headerGroupsLoading) {
            return (
                <div style={{
                    minWidth: '280px',
                    backgroundColor: '#fff',
                    borderRadius: '8px',
                    boxShadow: '0 3px 6px -4px rgba(0,0,0,0.12), 0 6px 16px 0 rgba(0,0,0,0.08), 0 9px 28px 8px rgba(0,0,0,0.05)',
                    padding: '20px',
                    textAlign: 'center'
                }}>
                    <Spin size="small" />
                </div>
            );
        }

        const filteredGroups = headerGroupList.filter(group =>
            group.name.toLowerCase().includes(searchText.toLowerCase())
        );

        return (
            <div style={{
                minWidth: '280px',
                backgroundColor: '#fff',
                borderRadius: '8px',
                boxShadow: '0 3px 6px -4px rgba(0,0,0,0.12), 0 6px 16px 0 rgba(0,0,0,0.08), 0 9px 28px 8px rgba(0,0,0,0.05)',
                padding: '8px 0'
            }}>
                <div style={{ padding: '8px 12px', borderBottom: '1px solid #f0f0f0' }}>
                    <Input
                        placeholder="Search groups..."
                        prefix={<SearchOutlined style={{ color: '#bfbfbf' }} />}
                        value={searchText}
                        onChange={(e) => setSearchText(e.target.value)}
                        allowClear
                        style={{ borderRadius: '6px' }}
                        onClick={(e) => e.stopPropagation()}
                    />
                </div>

                {filteredGroups.length > 0 ? (
                    filteredGroups.map(group => (
                        <div
                            key={group.id}
                            style={{
                                display: 'flex',
                                alignItems: 'center',
                                justifyContent: 'space-between',
                                padding: '8px 12px',
                                cursor: 'pointer',
                                transition: 'background 0.2s',
                                borderRadius: '4px',
                                margin: '2px 8px',
                                backgroundColor: selectedHeaderGroup?.id === group.id ? '#f0f8ff' : 'transparent'
                            }}
                            onMouseEnter={(e) => {
                                if (selectedHeaderGroup?.id !== group.id) {
                                    e.currentTarget.style.backgroundColor = '#f5f5f5';
                                }
                            }}
                            onMouseLeave={(e) => {
                                if (selectedHeaderGroup?.id !== group.id) {
                                    e.currentTarget.style.backgroundColor = 'transparent';
                                }
                            }}
                            onClick={() => handleSelectGroup(group)}
                        >
                            <span style={{
                                fontSize: '14px',
                                color: '#262626',
                                fontWeight: selectedHeaderGroup?.id === group.id ? 500 : 400
                            }}>
                                {group.name}
                            </span>
                            <SettingOutlined
                                style={{
                                    fontSize: '14px',
                                    color: '#8c8c8c',
                                    cursor: 'pointer',
                                    padding: '4px'
                                }}
                                onClick={(e) => handleSettingClick(e, group.id, group.name)}
                            />
                        </div>
                    ))
                ) : (
                    <div style={{ padding: '12px', textAlign: 'center', color: '#bfbfbf' }}>
                        No groups found
                    </div>
                )}
            </div>
        );
    };

    const getCurrentHeaderGroupName = () => {
        if (selectedHeaderGroup) {
            return selectedHeaderGroup.name;
        }
        if (groupTestCases.length > 0) {
            const firstCase = groupTestCases[0];
            return `${firstCase.testCase.TestName}`;
        }
        return 'Group Configuration';
    };

    return (
        <div className={styles.container}>
            <header className={styles.top}>
                <Flex align="middle" gap="16px" style={{ flex: 1 }}>
                    <div className={styles.backImg} onClick={goBack}>
                        <img src={back} alt="Card" className={styles.Img} />
                    </div>

                    <h1>Group Configuration</h1>
                    <div ref={dropdownRef}>
                        <Dropdown
                            dropdownRender={renderDropdownMenu}
                            trigger={['click']}
                            open={dropdownVisible}
                            onOpenChange={(visible) => setDropdownVisible(visible)}
                            disabled={headerGroupList.length === 0}
                        >
                            <Space className={styles.groupMenu} onClick={() => setDropdownVisible(!dropdownVisible)}>
                                <Text strong style={{ margin: 0 }}>
                                    <FolderOutlined style={{ marginRight: '10px' }} />
                                    {getCurrentHeaderGroupName()}
                                </Text>
                                <DownOutlined style={{ fontSize: '12px' }} />
                            </Space>
                        </Dropdown>
                    </div>
                </Flex>
                <Space size="middle">
                    <Button
                        icon={<DeleteOutlined />}
                        className={styles.topBtn}
                        style={{ color: '#F56C6C', border: '1px solid #F56C6C' }}
                        onClick={handleBtnDelete}
                    >
                        Delete Group
                    </Button>
                    <Button
                        icon={<PlusCircleOutlined />}
                        className={styles.topBtn}
                        onClick={handleOpenCreateModal}
                    >
                        Create New Group
                    </Button>
                    <Button
                        icon={<PlayCircleOutlined />}
                        className={styles.topBtn}
                        onClick={handleGroupDetailClick}
                    >
                        Group Detail
                    </Button>
                    <Button className={styles.saveBtn} onClick={handleSaveConfiguration}>
                        Save Configuration
                    </Button>
                </Space>
            </header>

            <div style={{ flex: 1, marginTop: '1px' }}>
                <div style={{ display: 'flex', height: '100%' }}>
                    <div className={styles.pageLeft}>
                        <Flex align="middle" style={{ marginBottom: 12, padding: '0 16px' }}>
                            <div className={styles.leftHeader}>
                                <span className={styles.leftHeaderTitle}>Group Test Case</span>
                                <span className={styles.leftHeaderTotal}>Total {groupTestCases.length}</span>
                            </div>
                        </Flex>
                        <Divider style={{ margin: '0 0 8px 0' }} />

                        <div className={styles.groupTitle}>
                            The system will run by Execution Sequence
                        </div>

                        {leftLoading ? (
                            <div style={{ padding: '16px', textAlign: 'center' }}>
                                <Spin size="small" />
                            </div>
                        ) : groupTestCases.length > 0 ? (
                            groupTestCases.map((item) => {
                                const detail = item.testCase;
                                return (
                                    <GroupItem
                                        key={detail.Id}
                                        id={detail.Id}
                                        name={detail.TestName}
                                        caseName={`${detail.TestId} ${detail.TestName}`}
                                        status={getStatusText(detail.RunResult)}
                                        statusValue={detail.RunResult}
                                        // lock display aligns with Run result: Pass -> Locked, Fail -> Unlocked
                                        isLocked={detail.RunResult === 1}
                                        total={0}
                                        stepCount={sortOrders[detail.Id] ?? 0}
                                        active={activeGroup === detail.Id}
                                        onClick={() => handleGroupItemClick(detail.Id)}
                                        onDelete={() => handleDeleteCaseFromGroup(item.mappingId)}
                                        onCaseNameClick={() => handleNavigateToSuiteDetail(detail.Id)}
                                        onNumberChange={(id, value) => {
                                            setSortOrders(prev => ({ ...prev, [id]: value }));
                                        }}
                                    />
                                );
                            })
                        ) : (
                            <div style={{ padding: '16px', textAlign: 'center', color: '#999' }}>
                                No test cases in this group
                            </div>
                        )}

                        <Button
                            type="dashed"
                            block
                            icon={<PlusOutlined />}
                            className={styles.addBtn}
                            onClick={handleAddTestCaseToGroup}
                            disabled={
                                !selectedHeaderGroup ||
                                !testCaseId ||
                                isCurrentTestCaseAlreadyInGroup
                            }
                        >
                            Add Current Test Case to Group
                        </Button>
                    </div>

                    <div className={styles.pageRight} style={{ width: '75%' }}>
                        <div className={styles.rightHeader}>
                            <div>
                                <h1>Group Name</h1>
                            </div>
                            <Divider style={{ margin: '0 0 16px 0' }} />
                            <div style={{ padding: '0 8px 12px 8px' }}>
                                <h2> {getCurrentHeaderGroupName()}</h2>
                                <Button
                                    type="primary"
                                    size="large"
                                    icon={<SyncOutlined />}
                                    onClick={handleRefreshParameters}
                                    loading={stepsLoading}
                                >
                                    Refresh Parameters
                                </Button>
                            </div>
                        </div>

                        <div>
                            <div className={styles.table}>
                                <h1>Test Case Step Summary</h1>
                                <Table<StepDataType>
                                    dataSource={currentStepsData()}
                                    columns={columns as any}
                                    pagination={false}
                                    showHeader={true}
                                    size="middle"
                                    rowClassName={() => 'step-row'}
                                    style={{ marginBottom: 16 }}
                                    loading={stepsLoading}
                                />

                                <Alert
                                    message={
                                        <Text type="secondary" style={{ fontSize: 14 }}>
                                            <span style={{ color: '#F29202', fontSize: 16, fontWeight: '500' }}>
                                                <ExclamationCircleFilled style={{ marginRight: '10px' }} />Notice:
                                            </span>
                                            Parameters collect from "Parameters" fields in STANDARDIZED TEST CASES; the system will automatically establish dependency relationships.
                                        </Text>
                                    }
                                    type="info"
                                    showIcon={false}
                                    banner
                                    className={styles.alert}
                                    style={{ background: '#E3E3E3', border: 'none', padding: '8px 12px' }}
                                />
                            </div>
                        </div>
                    </div>
                </div>
            </div>

            <CustomModal
                visible={deleteModalVisible}
                title="Really Delete?"
                content={`The group "${selectedHeaderGroup?.name || 'Unknown'}" will be permanently deleted.`}
                onConfirm={handleDeleteConfirm}
                onCancel={handleCloseDeleteModal}
                confirmLoading={deleteLoading}
            />

            <Modal
                title={editingGroup ? "Edit Group" : "Create New Group"}
                open={groupModalVisible}
                onCancel={handleCloseGroupModal}
                width={520}
                maskClosable={false}
                footer={[
                    <Button
                        key="cancel"
                        onClick={handleCloseGroupModal}
                        style={{
                            padding: '5px 16px',
                            fontSize: '14px',
                            fontWeight: 500,
                            border: '1px solid #d9d9d9',
                            borderRadius: '13px',
                            background: '#fff',
                            color: '#000'
                        }}
                    >
                        Cancel
                    </Button>,
                    <CommonButton
                        key="confirm"
                        loading={modalLoading}
                        onClick={handleSubmitGroup}
                        style={{
                            padding: '5px 16px',
                            borderRadius: '13px',
                            fontSize: '14px',
                            fontWeight: 500
                        }}
                    >
                        Confirm
                    </CommonButton>
                ]}
            >
                <div style={{ color: '#8c8c8c', fontSize: '12px' }}>
                    *Required
                </div>
                <Form
                    form={form}
                    layout="vertical"
                    name="groupForm"
                    style={{ marginTop: 20 }}
                >
                    <Form.Item
                        label={
                            <span>
                                Group Name
                            </span>
                        }
                        name="groupName"
                        rules={[
                            { required: true, message: 'Please enter a group name' },
                            { max: 100, message: 'Group name cannot exceed 100 characters' },
                            {
                                pattern: /^[a-zA-Z0-9\s\u4e00-\u9fa5_-]+$/,
                                message: 'Group name can only contain letters, numbers, spaces, underscores, hyphens, and Chinese characters'
                            }
                        ]}
                    >
                        <Input
                            placeholder={editingGroup ? editingGroup.name : "Please enter a group name. eg: Group of xxx"}
                            autoComplete="off"
                            allowClear
                        />
                    </Form.Item>
                </Form>
            </Modal>
        </div>
    );
};

export default GroupPage;