import React, { useState, useEffect } from 'react';
import { Flex, message, Button } from 'antd';
import { FileExcelOutlined } from '@ant-design/icons';
import { useLocation, useNavigate } from 'react-router-dom';
import './index.less';
// API & Query Hook
import { useQuery, useQueryClient } from 'react-query';
import { MakeSurePreProcessTestCase, getLibraryGet, getLibraryTable, libraryCreate, getSuiteList, getAccount, saveAccountCreate, importPRD, SaveCaseArchive } from '@/api/projectApi';
// Components
import TestCaseTable from './components/MainTable';
import SettingDrawer from './components/Drawer';
import { useSearchParams } from 'react-router-dom';
import ActionModal from '@/components/CommonActionModal/ActionModal';
import go from '@/assets/icon/go.png';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import CustomModalBlue from '@/components/CustomModalBlue/CustomModalBlue';
import CustomModalProcess from '@/components/CustomModalProcess/CustomModalProcess';
// 导入xlsx库
import * as XLSX from 'xlsx';

// Types
interface TestCase {
    AssociateTestSuite: string;
    // 后端原始字段
    LibraryId?: string;
    ProjectId?: string;
    SuiteId?: string;
    FileUploadId?: string;
    TestId?: string | null;
    TestName?: string;
    TestCaseDetail?: string;
    Module?: string;
    Priority?: number;
    Status?: string | null;
    ExpectedResult?: string;
    ActualResult?: string;
    TestPhase?: string;
    BaseVersion?: string | null;
    BaseModifyTime?: string | null;
    BaseModifierId?: string | null;
    BaseCreateTime?: string | null;
    BaseCreatorId?: string | null;
    Id?: string;
    Token?: string | null;
    // 前端别名字段
    id?: string;
    name?: string;
    testName?: string;
    moduleName?: string;
    priorityLevel?: number;
    preconditions?: string;
    testSteps?: string;
    expectedResults?: string;
    actualResults?: string;
    testDate?: string;
    // 新增：原始数据属性
    originalData?: PrdUploadData;
    // 新增：是否重复属性
    IsRepeated?: boolean;
    // 新增：key属性用于表格
    key?: number | string;
    // 新增：前置条件字段
    Precondition?: string;
}
interface TestSuite {
    id: string;
    name: string;
    description: string;
    caseCount: number;
    lastUpdated: string;
    accountId: string;
}
interface DrawerFormValues {
    id: string;
    name: string;
    projectId: string;
    url: string;
    role: string;
    sitemap: string;
    accountName: string;
    password: string;
}
interface DataItem {
    Id: number | string;
    Name: string;
}
// 新增：从首页传递的数据类型
interface PrdUploadData {
    FileUploadId: string;
    FileName: string;
    TestId?: string;
    TestName?: string;
    TestCaseName?: string;
    Module?: string;
    Priority?: string;
    TestPhase?: string;
    Preconditions?: string;
    TestSteps?: string;
    TestCaseDetail?: string;
    ExpectedResult?: string;
    ActualResult?: string;
    IsRepeated?: boolean;
    Id?: any;
    // 其他可能的数据字段
    [key: string]: any;
}

const Prd: React.FC = () => {
    const [selectedTestSuiteId, setSelectedTestSuiteId] = useState<string | null>(null);
    const [selectedTestObj, setSelectedTestSuite] = useState<TestSuite | null>(null);
    const [searchParams] = useSearchParams();
    const location = useLocation();
    const navigate = useNavigate();
    // 新增：从路由状态中获取上传的数据
    const [uploadData, setUploadData] = useState<PrdUploadData[]>([]);
    const [fileUploadId, setFileUploadId] = useState<string>('');
    const [isFromUpload, setIsFromUpload] = useState<boolean>(false);

    const [createld, setCreatelds] = useState<string>('');
    // 新增：导入确认模态框状态
    const [isImportConfirmModalOpen, setIsImportConfirmModalOpen] = useState(false);
    const [importConfirmValues, setImportConfirmValues] = useState({
        optionType: 'select',
        libraryId: '',
        newLibraryName: '',
        description: ''
    });

    // 新增：行选择状态
    const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
    const [selectedRows, setSelectedRows] = useState<TestCase[]>([]);

    // 在组件挂载时获取路由参数
    useEffect(() => {
        if (location.state) {
            const { fileUploadId, uploadData } = location.state;
            if (fileUploadId && uploadData) {
                setFileUploadId(fileUploadId);
                setUploadData(uploadData);
                setIsFromUpload(true);

                // 清空路由状态以避免重复处理
                navigate(location.pathname, { replace: true, state: {} });
            }
        }
    }, [location, navigate]);

    // 新增：处理从上传数据转换的测试用例
    const [uploadedTestCases, setUploadedTestCases] = useState<TestCase[]>([]);
    const [applyModalVisible, setApplyModalVisible] = useState(false);

    // 状态映射函数
    const mapStatus = (isRepeated: boolean): string => {
        return isRepeated ? 'Repeated' : 'New';
    };

    // 当uploadData变化时，转换为测试用例格式
    useEffect(() => {
        if (isFromUpload && uploadData.length > 0) {
            const newTestCases = uploadData.map((item, index) => ({
                key: index + 1,
                id: item.Id || `temp-${index}`,
                TestId: item.TestId || `TC-${index + 1}`,
                TestName: item.TestCaseName || item.TestName || '',
                Module: item.Module || '',
                Priority: item.Priority ? parseInt(item.Priority) : 0,
                TestPhase: item.TestPhase || '',
                TestCaseDetail: item.TestSteps || item.TestCaseDetail || '',
                ExpectedResult: item.ExpectedResult || '',
                ActualResult: item.ActualResult || '',
                Status: mapStatus(item.IsRepeated || false),
                IsRepeated: item.IsRepeated || false,
                BaseCreateTime: new Date().toISOString(),
                Precondition: item.Preconditions || '',
                preconditions: item.Preconditions || '',
                // 保存原始数据
                originalData: item,
                // 修复：添加必需的AssociateTestSuite属性
                AssociateTestSuite: '',
            }));
            setUploadedTestCases(newTestCases);
        }
    }, [uploadData, isFromUpload]);

    // 新增：搜索条件状态
    const [searchConditions, setSearchConditions] = useState({
        teststep: '',
        testCaseId: '',
        testCaseName: '',
        module: '',
        priority: '',
        status: '',
        testDate: null as Date[] | null,
        pageSize: 20,
        pageIndex: 1
    });

    // 新增：创建测试套件弹框状态
    const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
    const [createFormValues, setCreateFormValues] = useState({
        'name': '',
        'description': '',
    });

    // 新增：SettingsDrawer的状态
    const [settingsDrawerVisible, setSettingsDrawerVisible] = useState(false);
    const [drawerInitialValues, setDrawerInitialValues] = useState<Partial<DrawerFormValues>>({
        id: '',
        name: '',
        projectId: '',
        url: '',
        role: '',
        sitemap: '',
        accountName: '',
        password: '',
    });

    // 修复：扩展FieldConfig类型定义，支持更多输入类型
    type FieldConfig = {
        name: string;
        label: string;
        type: "text" | "radio" | "select";
        placeholder: string;
        rules: { required: boolean; message: string; }[];
        options?: { label: string; value: string }[];
    };

    const createFields: FieldConfig[] = [
        {
            name: "name",
            label: "Library",
            type: "text",
            placeholder: "Please enter a library name. eg: xxx Test Cases",
            rules: [{ required: true, message: "Please enter a category name" }],
        },
        {
            name: "description",
            label: "Description",
            type: "text",
            placeholder: "Please enter description.eg: Test xxx.com website",
            rules: [{ required: true, message: "Please enter description" }],
        },
    ];

    // 弹框状态
    const [testCases, setTestCases] = useState<TestCase[]>([]);
    const [rollbackLoading, setRollbackLoading] = useState(false);
    const [processModalVisible, setProcessModalVisible] = useState(false);

    // 分页状态
    const [current, setCurrent] = useState(1);
    const [pageSize, setPageSize] = useState(50);
    const queryClient = useQueryClient();

    // 获取左侧列表数据
    const { data, isError, error, refetch: refetchTestSuites } = useQuery('LibraryGet', async () => {
        const response = await getLibraryGet(
            {
                pageSize: 50,
                pageIndex: 1,
                sort: "id",
                sortType: "desc",
                totalCount: 0,
                projectId: getSelectedProject(),
                name: ""
            }
        );
        return response.data;
    });

    // suiteList接口
    const suiteList = async () => {
        const envId = sessionStorage.getItem('selectedEnvironmentId');
        const { data } = await getSuiteList({
            pageSize: 10,
            pageIndex: 1,
            sort: "id",
            sortType: "desc",
            totalCount: 0,
            projectId: getSelectedProject(),
            name: "",
            environmentId: envId || ''
        });
        return data;
    };
    const { data: suiteData } = useQuery('suiteList', suiteList);

    // 处理套件数据，提取需要的字段
    const suiteOptions = (() => {
        if (!suiteData) return [];
        if (!Array.isArray(suiteData.Data)) {
            console.warn('suiteData.Data不是数组:', suiteData);
            return [];
        }
        return suiteData.Data
            .filter((item: DataItem) => item.Id && item.Name)
            .map((item: DataItem) => ({
                value: item.Id.toString(),
                label: item.Name.toString()
            }));
    })();

    // 当 selectedTestSuiteId 或搜索条件变化时，发起带参数的请求
    const {
        data: tableData,
        isLoading: isTableLoading,
        isError: isTableError,
        refetch: refetchTableData,
        isFetching,
    } = useQuery(
        ['LibraryTable', selectedTestSuiteId, searchConditions],
        async () => {
            if (!selectedTestSuiteId) return { Data: [], Total: 0 };
            const apiParams = {
                pageSize: searchConditions.pageSize,
                pageIndex: searchConditions.pageIndex,
                sort: "id",
                sortType: "desc",
                totalCount: 0,
                testCaseIds: [],
                projectId: getSelectedProject(),
                suiteId: "",
                testId: "",
                libraryId: "",
                testCaseName: "",
                module: "",
                priority: "",
                status: "",
                testDateStart: "",
                testDateEnd: "",
                runStatus: []
            };

            // 特殊处理：如果selectedTestSuiteId是'ALL_TEST_CASE'，只传递projectId
            if (selectedTestObj?.name === 'ALL Test Cases') {
                apiParams.projectId = getSelectedProject();
                // 清空所有其他参数
                apiParams.suiteId = "";
                apiParams.testId = "";
                apiParams.libraryId = "";
                apiParams.testCaseName = "";
                apiParams.module = "";
                apiParams.priority = "";
                apiParams.status = "";
                apiParams.testDateStart = "";
                apiParams.testDateEnd = "";
            }
            // 普通测试套件，传递libraryId
            else if (selectedTestSuiteId) {
                apiParams.libraryId = selectedTestSuiteId;
            }

            const res = await getLibraryTable({ ...apiParams, ...searchConditions });
            return { Data: res.data, total: res.data.Total || res.data.length };
        },
        {
            enabled: !!selectedTestSuiteId && !isFromUpload, // 如果是上传数据，不调用API
            refetchOnWindowFocus: false,
        }
    );

    // 确保在处理testSuites数据时，"ALL Test Cases"项正确存在
    const testSuites: TestSuite[] = Array.isArray(data?.Data)
        ? data.Data.map((item: any) => ({
            id: item.Id,
            name: item.Name,
            description: item.Description || '',
            caseCount: item.Count || 0,
            lastUpdated: item.BaseModifyTime || '',
            accountId: item.AccountId || ''
        }))
        : [];

    // 监听tableData变化，映射并更新testCases状态
    useEffect(() => {
        if (Array.isArray(tableData?.Data?.Data)) {
            const mappedData = tableData.Data.Data.map((item: any) => ({
                Id: item.Id,
                TestName: item.TestName,
                Module: item.Module || '',
                Priority: item.Priority || '',
                TestPhase: item.TestPhase || '',
                Precondition: item.Precondition || '',
                TestCaseDetail: item.TestCaseDetail || '',
                ExpectedResult: item.ExpectedResult || '',
                ActualResult: item.ActualResult || '',
                BaseCreateTime: item.BaseCreateTime || '',
                TestId: item.TestId || '',
                Tag: item.Tag || '',
                Status: item.Status || '',
                // 添加前端别名字段
                id: item.Id,
                name: item.TestName,
                testName: item.TestName,
                moduleName: item.Module,
                priorityLevel: item.Priority,
                preconditions: item.Precondition || item.Preconditions || '',
                testSteps: item.TestCaseDetail || '',
                expectedResults: item.ExpectedResult,
                actualResults: item.ActualResult,
                testDate: item.BaseCreateTime,
                testId: item.TestId,
                // 修复：添加必需的AssociateTestSuite属性
                AssociateTestSuite: ''
            }));
            setTestCases(mappedData);
        }
    }, [tableData]);

    // 表格错误处理
    useEffect(() => {
        const libraryId = searchParams.get('libraryId');
        if (libraryId && data?.Data) {
            const selectedSuite = data.Data.find((suite: any) => suite.Id === libraryId);
            if (selectedSuite) {
                setSelectedTestSuiteId(libraryId);
                setSelectedTestSuite({
                    id: selectedSuite.Id,
                    name: selectedSuite.Name,
                    description: selectedSuite.Description || '',
                    caseCount: selectedSuite.Count || 0,
                    lastUpdated: selectedSuite.BaseModifyTime || '',
                    accountId: selectedSuite.AccountId || ''
                });
            }
        }
    }, [searchParams, data]);

    const goBackPage = () => {
        navigate('/home');
    }

    // 确认框
    const handleProcessConfirm = () => {
        setProcessModalVisible(false);
        navigate('/preprocessing', {
            state: {
                title: 'Preprocessing',
                status: 'In progress',
                buttonType: 'default'
            }
        });
    };

    const handlePageChange = (page: number, pageSize?: number) => {
        setCurrent(page);
        if (pageSize) {
            setPageSize(pageSize);
            setSearchConditions(prev => ({
                ...prev,
                pageSize: pageSize,
                pageIndex: page
            }));
        }
    };

    const refreshData = () => {
        setCurrent(1);
        queryClient.invalidateQueries(['LibraryTable', selectedTestSuiteId, searchConditions]);
    };

    if (isError || isTableError) {
        return (
            <div>
                {isError && <p>加载测试套件失败: {(error as Error).message}</p>}
                {isTableError && <p>加载测试用例失败: {(error as Error).message}</p>}
            </div>
        );
    }

    // 修改：合并上传的测试用例和从API获取的测试用例
    const displayTestCases = isFromUpload ? uploadedTestCases : testCases;
    const displayTotal = isFromUpload ? uploadedTestCases.length : (tableData?.total || 0);

    // 获取本地存储的项目信息
    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 处理创建测试套件表单提交
    const handleCreateModalOk = async (values: Record<string, any>) => {
        try {
            const apiParams = {
                ...values,
                projectId: getSelectedProject()
            };
            console.log('创建测试套件API参数:', apiParams);
            const res = await libraryCreate(apiParams);
            if (res.data && res.data.Tag === 1) {
                message.success('创建成功');
                closeCreateModal();
                refreshTestSuitesList();
            } else {
                message.error(res.data?.Message || '创建失败');
            }
        } catch (error: any) {
            message.error(`创建失败: ${error.message || '未知错误'}`);
        }
    };

    // 关闭创建测试套件弹框
    const closeCreateModal = () => {
        setIsCreateModalOpen(false);
        setCreateFormValues({
            'name': '',
            'description': '',
        });
    };

    // 打开SettingsDrawer的函数
    const openSettingsDrawer = async () => {
        if (selectedTestObj) {
            try {
                const res = await getAccount({ libraryId: selectedTestObj.id });
                setSettingsDrawerVisible(true);
                if (res.data.Tag === 1 && res.data.Data != null) {
                    let data = res.data.Data;
                    setDrawerInitialValues({
                        id: data.Id || '',
                        name: data.AccountName || '',
                        projectId: getSelectedProject() || '',
                        url: data.URL || '',
                        role: data.Role || '',
                        sitemap: data.SiteMap || '',
                        accountName: data.AccountName || '',
                        password: data.Password || '',
                    });
                } else {
                    setDrawerInitialValues({
                        id: '',
                        name: '',
                        projectId: '',
                        url: '',
                        role: '',
                        sitemap: '',
                        accountName: '',
                        password: '',
                    });
                }
            } catch (error) {
                console.error('获取账户信息失败:', error);
            }
        }
    };

    // 新增导入弹框
    const handleApplyCancel = () => {
        setApplyModalVisible(false);
    };

    const handleApplyConfirm = async () => {
        setRollbackLoading(true);
        setApplyModalVisible(false);

        try {
            // 这里调用预处理的API
            const res = await MakeSurePreProcessTestCase({
                ProjectId: getSelectedProject(),
                FileUploadId: createld,
                TestAccountld: '',
            });

            if (res.data.Tag === 1) {
                message.success(res.data.Message || '预处理启动成功');
                setRollbackLoading(false);
            }
        } catch (error: any) {
            message.error(`预处理失败: ${error.message || '未知错误'}`);
            setRollbackLoading(false);
        }
    };

    // 修改 openImportConfirmModal 函数，添加一个参数来区分按钮
    const openImportConfirmModal = async (type: 'Excel' | 'preprocess') => {
        if (type === 'Excel') {
            console.log('打开导入Excel弹框');
        } else if (type === 'preprocess') {
            try {
                // 调用接口，传入表格中渲染的所有数据
                const res = await SaveCaseArchive(getSelectedProject(), displayTestCases);

                // 可以根据接口返回的数据做相应处理
                if (res.data && res.data.Tag === 1) {
                    setCreatelds(res.data.Data);
                    setApplyModalVisible(true); // 显示预处理确认弹框
                } else {
                    message.error(res.data?.Message || '预处理启动失败');
                }
            } catch (error: any) {
                console.error('预处理调用失败:', error);
                message.error(`预处理失败: ${error.message || '未知错误'}`);
            }
        }
    };

    // 处理SettingsDrawer的保存
    const handleSettingsSave = async (values: any) => {
        setSettingsDrawerVisible(false);
        try {
            const libraryId = selectedTestObj?.id;
            if (!libraryId) {
                message.error('未选中测试套件，无法保存设置');
                return;
            }
            const requestParams = {
                ...values,
                libraryId,
                projectId: getSelectedProject()
            };
            const response = await saveAccountCreate(requestParams);
            if (response.data && response.data.Tag === 1) {
                message.success('设置保存成功');
                refetchTestSuites();
                refetchTableData();
            } else {
                message.error(response.data?.Message || '设置保存失败');
            }
        } catch (error: any) {
            console.error('保存设置失败:', error);
            message.error(error.message || '保存设置失败，请重试');
        }
    }

    // 新增：刷新左侧测试套件列表的函数
    const refreshTestSuitesList = () => {
        refetchTestSuites();
    };

    // 新增：关闭导入确认模态框
    const closeImportConfirmModal = () => {
        setIsImportConfirmModalOpen(false);
        setImportConfirmValues({
            optionType: 'select',
            libraryId: '',
            newLibraryName: '',
            description: ''
        });
    };

    // 新增：处理行选择变化
    const handleRowSelectChange = (newSelectedRowKeys: React.Key[], newSelectedRows: TestCase[]) => {
        setSelectedRowKeys(newSelectedRowKeys);
        setSelectedRows(newSelectedRows);
    };

    // 新增：处理导入确认表单提交
    const handleImportConfirm = async (values: any) => {
        console.log("导入确认参数:", values);
        console.log("当前fileUploadId:", fileUploadId);
        console.log("当前选中的测试用例:", selectedRows);

        // 直接从参数中获取最新的值
        const currentFileId = fileUploadId;
        const currentProjectId = getSelectedProject();

        // 修改检查条件：允许 0 作为有效的文件ID
        if (currentFileId === null || currentFileId === undefined || currentFileId === '') {
            message.warning('未获取到上传文件ID，请重新上传');
            return;
        }

        // 检查项目ID
        if (!currentProjectId) {
            message.warning('未找到选中的项目信息');
            return;
        }

        console.log('验证通过，开始导入...');
        let libraryIdToUse = '';
        let testAccountId = '';

        try {
            // 如果用户选择创建新库
            if (values.optionType === 'create') {
                if (!values.newLibraryName?.trim()) {
                    message.warning('请输入新库名称');
                    return;
                }

                // 创建新库
                const createRes = await libraryCreate({
                    projectId: currentProjectId,
                    name: values.newLibraryName,
                    description: values.description
                });

                if (createRes?.data?.Tag !== 1) {
                    throw new Error(createRes?.data?.Message || '创建库失败');
                }

                libraryIdToUse = createRes.data.Data;
                message.success('库创建成功');
            } else {
                // 使用现有库
                if (!values.libraryId) {
                    message.warning('请选择库');
                    return;
                }
                libraryIdToUse = values.libraryId;

                // 根据libraryId查找对应的库项，获取AccountId
                const targetLibrary = testSuites.find((item: TestSuite) => item.id === libraryIdToUse);
                if (targetLibrary && targetLibrary.accountId) {
                    testAccountId = targetLibrary.accountId;
                    console.log("找到AccountId:", testAccountId);
                } else {
                    console.warn('未找到对应库的AccountId，继续执行');
                }
            }

            // 将选中的测试用例转换为后端需要的格式
            // 使用uploadedTestCases中的最新数据，而不是selectedRows中可能过时的数据
            const selectedIds = selectedRows.map(row => row.Id || row.id);
            const latestTestCases = uploadedTestCases.filter(testCase =>
                selectedIds.includes(testCase.Id || testCase.id)
            );

            const updatedTestCases = latestTestCases.map(testCase => ({
                ...testCase.originalData,
                // 使用编辑后的数据覆盖原始数据中的对应字段
                testId: testCase.originalData?.TestCaseID,
                TestName: testCase.TestName || testCase.originalData?.TestName,
                TestPhase: testCase.TestPhase || testCase.originalData?.TestPhase,
                TestCaseDetail: testCase.TestCaseDetail || testCase.originalData?.TestCaseDetail,
                ExpectedResult: testCase.ExpectedResult || testCase.originalData?.ExpectedResult,
                Module: testCase.Module || testCase.originalData?.Module,
                Preconditions: testCase.Precondition || testCase.preconditions || testCase.originalData?.Preconditions,
                projectId: currentProjectId,
                libraryId: libraryIdToUse,
                fileUploadId: currentFileId.toString()
            }));

            console.log('准备导入的PRD测试用例:', updatedTestCases);
            // return false;
            // 调用PRD导入API，传递测试用例数组
            const importRes = await importPRD(updatedTestCases);

            if (importRes?.status !== 200) {
                throw new Error(importRes.data?.message || '导入失败');
            }

            message.success('导入成功');

            // 重置上传状态和选择状态
            setIsFromUpload(false);
            setUploadedTestCases([]);
            setSelectedRowKeys([]);
            setSelectedRows([]);

            // 导航到库页面
            setTimeout(() => {
                navigate(`/library?libraryId=${libraryIdToUse}`);
            }, 1000);

            closeImportConfirmModal();
        } catch (error: any) {
            console.error('导入错误详情:', error);
            message.error(`操作失败: ${error.message || '未知错误'}`);
        }
    };

    // 新增：动态生成导入确认字段配置
    const getImportConfirmFields = (): FieldConfig[] => {
        const libraryOptions = (testSuites || []).map((lib: TestSuite) => ({
            label: lib.name,
            value: lib.id
        }));

        const baseFields: FieldConfig[] = [
            {
                name: "optionType",
                label: "Select or Create",
                type: "radio",
                placeholder: "Please choose or create a library",
                rules: [{ required: true, message: "Please choose an option" }],
                options: [
                    { label: "Select a library", value: "select" },
                    { label: "Create a library", value: "create" }
                ]
            }
        ];

        if (importConfirmValues.optionType === 'select') {
            return [
                ...baseFields,
                {
                    name: "libraryId",
                    label: "Library",
                    type: "select",
                    placeholder: "Please select a library",
                    rules: [{ required: true, message: "Please select a library" }],
                    options: libraryOptions
                }
            ];
        } else {
            return [
                ...baseFields,
                {
                    name: "newLibraryName",
                    label: "Library Name",
                    type: "text",
                    placeholder: "Please enter a library name. eg: xxx Test Cases",
                    rules: [{ required: true, message: "Please enter a library name" }]
                },
                {
                    name: "description",
                    label: "Description",
                    type: "text",
                    placeholder: "Please enter description. eg: Test xxx.com website",
                    rules: [{ required: true, message: "Please enter description" }]
                }
            ];
        }
    };

    // 新增：导出Excel功能
    const exportToExcel = () => {
        try {
            // 获取当前要导出的数据
            const dataToExport = isFromUpload ? uploadedTestCases : testCases;

            if (!dataToExport || dataToExport.length === 0) {
                message.warning('没有数据可导出');
                return;
            }

            // 准备Excel数据 - 将测试用例数据转换为适合表格的格式，使用英文表头
            const excelData = dataToExport.map((item, index) => ({
                'No.': index + 1,
                'Test Case ID': item.TestId,
                'Test Case Name': item.TestName || item.name || item.testName || '',
                'Module': item.Module || item.moduleName || '',
                'Priority': item.Priority || item.priorityLevel || '',
                'Test Phase': item.TestPhase || '',
                'Preconditions': item.Precondition || item.preconditions || '',
                'Test Steps': item.TestCaseDetail || item.testSteps || '',
                'Expected Result': item.ExpectedResult || item.expectedResults || '',
                'Actual Result': item.ActualResult || item.actualResults || '',
                'Status': item.Status || '',
                'Create Time': item.BaseCreateTime || item.testDate || '',
                'Is Repeated': item.IsRepeated ? 'Yes' : 'No',
                'Associate Test Suite': item.AssociateTestSuite || ''
            }));

            // 创建工作簿和工作表
            const wb = XLSX.utils.book_new();
            const ws = XLSX.utils.json_to_sheet(excelData);

            // 设置列宽（可选）
            const colWidths = [
                { wch: 8 },   // No.
                { wch: 15 },  // Test Case ID
                { wch: 30 },  // Test Case Name
                { wch: 15 },  // Module
                { wch: 8 },   // Priority
                { wch: 15 },  // Test Phase
                { wch: 30 },  // Preconditions
                { wch: 40 },  // Test Steps
                { wch: 40 },  // Expected Result
                { wch: 40 },  // Actual Result
                { wch: 10 },  // Status
                { wch: 20 },  // Create Time
                { wch: 10 },  // Is Repeated
                { wch: 20 },  // Associate Test Suite
            ];
            ws['!cols'] = colWidths;

            // 将工作表添加到工作簿
            XLSX.utils.book_append_sheet(wb, ws, 'Test Cases');

            // 生成文件名（包含当前时间）
            const now = new Date();
            const fileName = `test_cases_${now.getFullYear()}-${(now.getMonth() + 1).toString().padStart(2, '0')}-${now.getDate().toString().padStart(2, '0')}_${now.getHours().toString().padStart(2, '0')}-${now.getMinutes().toString().padStart(2, '0')}-${now.getSeconds().toString().padStart(2, '0')}.xlsx`;

            // 导出文件
            XLSX.writeFile(wb, fileName);

            message.success(`Successfully exported ${dataToExport.length} test cases`);
        } catch (error) {
            console.error('导出Excel失败:', error);
            message.error('Export failed, please try again');
        }
    };

    // 新增：导出选中行的Excel功能
    const exportSelectedToExcel = () => {
        try {
            if (selectedRows.length === 0) {
                message.warning('Please select test cases to export');
                return;
            }
            console.log('导出选中数据:', selectedRows);

            // 准备Excel数据 - 只导出选中的数据，使用英文表头
            const excelData = selectedRows.map((item, index) =>
            ({

                'No.': index + 1,
                'Test Case ID': item.TestId,
                'Test Case Name': item.TestName || item.name || item.testName || '',
                'Module': item.Module || item.moduleName || '',
                'Priority': item.Priority || item.priorityLevel || '',
                'Test Phase': item.TestPhase || '',
                'Preconditions': item.Precondition || item.preconditions || '',
                'Test Steps': item.TestCaseDetail || item.testSteps || '',
                'Expected Result': item.ExpectedResult || item.expectedResults || '',
                'Actual Result': item.ActualResult || item.actualResults || '',
                'Status': item.Status || '',
                'Create Time': item.BaseCreateTime || item.testDate || '',
                'Is Repeated': item.IsRepeated ? 'Yes' : 'No',
                'Associate Test Suite': item.AssociateTestSuite || ''
            }));

            // 创建工作簿和工作表
            const wb = XLSX.utils.book_new();
            const ws = XLSX.utils.json_to_sheet(excelData);

            // 设置列宽
            const colWidths = [
                { wch: 8 },   // No.
                { wch: 15 },  // Test Case ID
                { wch: 30 },  // Test Case Name
                { wch: 15 },  // Module
                { wch: 8 },   // Priority
                { wch: 15 },  // Test Phase
                { wch: 30 },  // Preconditions
                { wch: 40 },  // Test Steps
                { wch: 40 },  // Expected Result
                { wch: 40 },  // Actual Result
                { wch: 10 },  // Status
                { wch: 20 },  // Create Time
                { wch: 10 },  // Is Repeated
                { wch: 20 },  // Associate Test Suite
            ];
            ws['!cols'] = colWidths;

            XLSX.utils.book_append_sheet(wb, ws, 'Selected Test Cases');

            const now = new Date();
            const fileName = `selected_test_cases_${now.getFullYear()}-${(now.getMonth() + 1).toString().padStart(2, '0')}-${now.getDate().toString().padStart(2, '0')}_${now.getHours().toString().padStart(2, '0')}-${now.getMinutes().toString().padStart(2, '0')}-${now.getSeconds().toString().padStart(2, '0')}.xlsx`;

            XLSX.writeFile(wb, fileName);

            message.success(`Successfully exported ${selectedRows.length} selected test cases`);
        } catch (error) {
            console.error('导出选中数据失败:', error);
            message.error('Export failed, please try again');
        }
    };

    // 修改 Export as Excel 按钮的点击事件
    const handleExportClick = () => {
        // 如果有选中的行，只导出选中的数据；否则导出全部数据
        if (selectedRows.length > 0) {
            exportSelectedToExcel();
        } else {
            exportToExcel();
        }
    };

    return (
        <div className="library-page">
            <div className='top-bar'>
                <div className='font'>
                    <h1 onClick={goBackPage} >Generate Test Cases</h1>
                </div>
                <div className='import-btn'>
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
                        onClick={handleExportClick}
                    >
                        Export as Excel {selectedRows.length > 0 ? `(${selectedRows.length})` : ''}
                    </Button>
                    <CommonButton
                        shape="round"
                        style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            height: '32px'
                        }}
                        onClick={() => openImportConfirmModal('preprocess')}
                    >
                        <img src={go} alt="go" style={{ marginRight: '4px' }} />
                        Preprocess {selectedRows.length > 0 ? `(${selectedRows.length})` : ''}
                    </CommonButton>
                </div>
            </div>

            <Flex className="library">
                <div className="rightPanel">
                    <div className="main">
                        <TestCaseTable
                            refreshTestSuites={refreshTestSuitesList}
                            data={displayTestCases}
                            loading={isFromUpload ? false : (isTableLoading || isFetching)}
                            total={displayTotal}
                            pageSize={pageSize}
                            current={current}
                            onChangePage={handlePageChange}
                            refresh={refreshData}
                            testSuites={testSuites}

                            onOpenSettingsDrawer={openSettingsDrawer}
                            suiteOptions={suiteOptions}

                            selectedTestSuiteId={selectedTestSuiteId}
                            showWarningIcon={selectedTestObj?.accountId === '0'}
                            isFromUpload={isFromUpload}
                            rowSelection={{
                                selectedRowKeys,
                                onChange: handleRowSelectChange,
                            }}
                            onDataUpdate={(updatedData) => {
                                if (isFromUpload) {
                                    setUploadedTestCases(updatedData);
                                } else {
                                    // 对于非上传模式，直接更新本地状态
                                    setTestCases(updatedData);
                                }
                            }}
                        />
                    </div>
                </div>
                {/* 创建测试套件弹框 */}
                <ActionModal
                    title="New Library"
                    visible={isCreateModalOpen}
                    onOk={handleCreateModalOk}
                    onCancel={closeCreateModal}
                    confirmText="Confirm"
                    fields={createFields}
                    values={createFormValues}
                    onChange={(values) => setCreateFormValues(values as { name: string; description: string; })}
                />

                {/* 设置按钮 */}
                <SettingDrawer
                    visible={settingsDrawerVisible}
                    onClose={() => setSettingsDrawerVisible(false)}
                    onSave={handleSettingsSave}
                    initialValues={drawerInitialValues as DrawerFormValues}
                    onUpload={() => {
                        message.success('文件上传成功');
                        refetchTestSuites();
                    }}
                    onDownload={() => {
                        message.success('文件下载成功');
                    }}
                />
                {/* 新增：导入确认模态框 */}
                <ActionModal
                    title="Import to library"
                    visible={isImportConfirmModalOpen}
                    onOk={handleImportConfirm}
                    onCancel={closeImportConfirmModal}
                    confirmText="Confirm"
                    fields={getImportConfirmFields()}
                    values={importConfirmValues}
                    onChange={(values) => setImportConfirmValues(prev => ({ ...prev, ...values }))}
                />

                <CustomModalBlue
                    visible={applyModalVisible}
                    title="Confirm to preprocess ?"
                    content="The processing will take a few minutes"
                    onCancel={handleApplyCancel}
                    onConfirm={handleApplyConfirm}
                    confirmLoading={rollbackLoading}
                />

                <CustomModalProcess
                    visible={processModalVisible}
                    title="Processing"
                    content=""
                    buttonText='Go to Preprocessing Page'
                    onConfirm={handleProcessConfirm}
                />
            </Flex>
        </div>
    );
};

export default Prd;