import React, { useState, useEffect, useMemo, useRef } from 'react';
import { AutoComplete, Button, Flex, message } from 'antd';
import { RedoOutlined } from '@ant-design/icons';
import './index.less';

// API & Query Hook
import { useQuery, useQueryClient } from 'react-query';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { getLibraryGet, getLibraryTable, getDomCensusBatches, deleteLibrary, libraryCreate, getSuiteList, getAccount, saveAccountCreate, createOrUpdateTest } from '@/api/projectApi';
import { getDriftVersionSummary, rerunDriftChangedCases, getRoleHandleSummary } from '@/api/harnessService';
import { resolveSelectedEnvironment } from '@/utils/environment';

// Components
import SidebarPanel from './components/LeftPanel';
import TestCaseTable from './components/MainTable';
import SettingDrawer from './components/Drawer/Drawer';
import SearchPanel from './components/TopPanel';
import ActionModal from '@/components/CommonActionModal/ActionModal';
import CustomModal from '@/components/CustomModal/CustomModal';
import UiDriftReasons from '@/components/UiDriftReasons';

// Types
interface TestCase {
    AssociateTestSuite: string;
    // 后端原始字段
    LibraryId?: string;
    ProjectId?: string;
    SuiteId?: string;
    FileUploadId?: string;
    TestId?: string;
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
    Id: number | string; // id 可能是数字或字符串
    Name: string;
    // 如果还有其他属性，也可以在这里添加
}

/** 左侧「全部用例」展示文案（兼容接口仍返回旧名 ALL Test Cases） */
const ALL_TEST_CASES_LABEL = 'All Test Cases';
const isAllTestCasesLibraryItem = (name: string) =>
    name === ALL_TEST_CASES_LABEL || name === 'ALL Test Cases';

const Library: React.FC = () => {
    const [selectedTestSuiteId, setSelectedTestSuiteId] = useState<string | null>(null);
    const [selectedTestObj, setSelectedTestSuite] = useState<TestSuite | null>(null);
    const [searchParams] = useSearchParams();
    // Deep-link support: /library?tag=ui-drift pre-applies the tag filter
    // (the DriftRecoveryCard "去审核" button links here).
    const urlTag = searchParams.get('tag') || '';
    // Deep-link support for versioned drift triage (the Homepage Baseline
    // Version card chips navigate here): /library?uiDriftStatus=changed&driftBaselineVersion=v1.2
    // pre-applies the drift verdict + baseline version filters. Values outside
    // the single-select filter domain ('changed' | 'drifted' | 'unchanged') are
    // ignored.
    const urlDriftStatus = searchParams.get('uiDriftStatus');
    const urlDriftBaselineVersion = searchParams.get('driftBaselineVersion') || '';
    // Deep-link support for role-permission handling (the Homepage Role Handling
    // tab chips navigate here): /library?roleHandleStatus=role_wall pre-applies
    // the RoleHandleStatus filter. Values outside the filter domain are ignored.
    const urlRoleHandleStatus = searchParams.get('roleHandleStatus');

    // 新增：搜索条件状态
    const [searchConditions, setSearchConditions] = useState({
        teststep: '',
        testCaseId: '',
        testCaseName: '',
        module: '',
        priority: '',
        status: '',
        tag: urlTag, // Case tag filter (e.g. "ui-drift" for drift-generated review-required smoke cases)
        testDate: null as Date[] | null,// 日期范围，格式为 [startDate, endDate]
        pageSize: 20,
        pageIndex: 1
    });

    // 新增：版本和MapType状态
    const [selectedVersion, setSelectedVersion] = useState<string>('all');
    const [selectedMapType, setSelectedMapType] = useState<number | undefined>(undefined);

    // Versioned UI-drift triage (spec: versioned-baseline-drift-triage):
    // driftVersion — selected baseline version ("" = no version filter);
    // driftStatusFilter — single-select verdict filter (undefined = no filter).
    // Both initialize from the URL deep-link (Homepage Baseline card chips).
    const [driftVersion, setDriftVersion] = useState<string>(urlDriftBaselineVersion);
    const [driftStatusFilter, setDriftStatusFilter] = useState<'changed' | 'drifted' | 'unchanged' | undefined>(
        urlDriftStatus === 'changed' || urlDriftStatus === 'drifted' || urlDriftStatus === 'unchanged'
            ? urlDriftStatus
            : undefined
    );
    // Role-permission handling (spec: role-permission-handling-and-case-dualization
    // Task 5.1): single-select RoleHandleStatus filter (undefined = no filter),
    // initialized from the URL deep-link (Homepage Role Handling tab chips).
    // "pending" = medium-confidence privileged clones awaiting confirmation
    // (backend-derived — RoleHandleDetail empty or containing "pending").
    const [roleHandleFilter, setRoleHandleFilter] = useState<
        'role_wall' | 'role_privileged' | 'needs_human' | 'pending' | undefined
    >(
        urlRoleHandleStatus === 'role_wall'
            || urlRoleHandleStatus === 'role_privileged'
            || urlRoleHandleStatus === 'needs_human'
            || urlRoleHandleStatus === 'pending'
            ? (urlRoleHandleStatus as 'role_wall' | 'role_privileged' | 'needs_human' | 'pending')
            : undefined
    );
    const [isRerunningChanged, setIsRerunningChanged] = useState(false);
    const navigate = useNavigate();

    // 新增：创建测试套件弹框状态
    const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
    const [createFormValues, setCreateFormValues] = useState({
        'name': '',
        'description': '',
    });

    // 新增：控制Drawer显示的状态
    const [isDrawerVisible, setIsDrawerVisible] = useState(false);
    // 新增：编辑时选中的测试套件
    const [editTestSuite, setEditTestSuite] = useState<TestSuite | null>(null);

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

    // 定义弹框字段配置
    type FieldConfig = {
        name: string;
        label: string;
        type: "text";
        placeholder: string;
        rules: { required: boolean; message: string; }[];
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
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [testCases, setTestCases] = useState<TestCase[]>([]);
    const [deletingThemeId, setDeletingThemeId] = useState<string | null>(null);

    // 分页状态
    const [current, setCurrent] = useState(1);
    const [pageSize, setPageSize] = useState(20); // 默认每页显示 20 条
    const [sortField, setSortField] = useState<string>('id');
    const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

    const queryClient = useQueryClient();

    // 获取左侧列表数据
    const { data, isLoading, isError, error, refetch: refetchTestSuites } = useQuery('LibraryGet', async () => {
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
            environmentId: envId,
            pageSize: 100,
            pageIndex: 1,
            sort: "id",
            sortType: "desc",
            totalCount: 0,
            projectId: getSelectedProject(),
            name: ""
        });
        return data;
    };

    const { data: suiteData } = useQuery('suiteList', suiteList);
    // 处理套件数据，提取需要的字段
    const suiteOptions = (() => {
        if (!suiteData) return [];

        if (!Array.isArray(suiteData.Data)) {
            console.warn('suiteData.Data is not an array:', suiteData);
            return [];
        }

        return suiteData.Data
            .filter((item: DataItem) => item.Id && item.Name)
            .map((item: DataItem) => ({
                value: item.Id.toString(),
                label: isAllTestCasesLibraryItem(item.Name.toString())
                    ? ALL_TEST_CASES_LABEL
                    : item.Name.toString()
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
        ['LibraryTable', selectedTestSuiteId, searchConditions, selectedVersion, selectedMapType, sortField, sortOrder, driftVersion, driftStatusFilter, roleHandleFilter],
        async () => {
            if (!selectedTestSuiteId) return { Data: [], Total: 0 };

            const apiParams = {
                pageSize: searchConditions.pageSize,
                pageIndex: searchConditions.pageIndex,
                sort: sortField,
                sortType: sortOrder === 'asc' ? 'asc' : 'desc',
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
                runStatus: [],
                version: selectedVersion === 'all' ? '' : selectedVersion, // 添加版本参数
                mapType: selectedMapType, // 添加MapType参数
                // Versioned UI-drift triage filters: verdict status
                // (changed/unchanged, undefined = no filter) + the baseline
                // version the verdict targets ("" = all versions).
                uiDriftStatus: driftStatusFilter,
                driftBaselineVersion: driftVersion || '',
                // Role-permission handling filter (role_wall/role_privileged/
                // needs_human, undefined = no filter).
                roleHandleStatus: roleHandleFilter
            };

            console.log('selectedTestObj', selectedTestObj);
            // 特殊处理：如果selectedTestSuiteId是'ALL_TEST_CASE'，只传递projectId
            if (selectedTestSuiteId === 'all') {
                console.log('Loading all test cases');
                apiParams.projectId = getSelectedProject();
                apiParams.suiteId = "";
                apiParams.libraryId = ""; // 清空
                // 其他字段也清空或留空
            } else if (selectedTestSuiteId) {
                apiParams.libraryId = selectedTestSuiteId;
            }

            console.log('API request params:', { ...apiParams, ...searchConditions });
            const res = await getLibraryTable({ ...apiParams, ...searchConditions });
            console.log('Full API response:', res);
            return { Data: res.data, total: res.data.Total || res.data.length };
        },
        {
            enabled: !!selectedTestSuiteId,
            refetchOnWindowFocus: false,
        }
    );

    // Versioned UI-drift triage: baseline-version options for the stats block
    // dropdown — deduped non-empty BaselineVersion stamps from the latest DOM
    // census batches (batches come back newest first). Empty result → the
    // AutoComplete falls back to free-text manual input.
    const { data: driftVersionOptions, refetch: refetchDriftVersions } = useQuery(
        ['DomCensusBatchVersions', localStorage.getItem('selectedProject')],
        async () => {
            const response = await getDomCensusBatches({ projectId: getSelectedProject(), top: 20 });
            const batches = Array.isArray(response.data?.Data) ? response.data.Data : [];
            const seen = new Set<string>();
            const versions: { value: string; label: string; name: string; probeTime?: string }[] = [];
            batches.forEach((batch: any) => {
                // Version master (master-data revision): the option value stays
                // the stable version code (filters + deep-links key on it); the
                // label shows versionName || versionCode.
                const code = String(batch?.VersionCode ?? batch?.BaselineVersion ?? batch?.baselineVersion ?? '').trim();
                if (!code || seen.has(code)) {
                    return;
                }
                seen.add(code);
                const name = String(batch?.VersionName ?? batch?.versionName ?? '').trim();
                versions.push({
                    value: code,
                    label: name ? `${name} (${code})` : code,
                    name,
                    // Display-only: latest probe stamp for this version (batches
                    // arrive newest first, so the first occurrence is the latest
                    // probe). Used by the compact stats bar version meta text.
                    probeTime: String(batch?.ProbeTime ?? '').trim() || undefined,
                });
            });
            return versions;
        },
        { refetchOnWindowFocus: false }
    );

    // Versioned UI-drift triage: per-version changed/unchanged/not_checked
    // counts + the version_distortion warning flag for the stats block chips.
    const { data: driftSummary, refetch: refetchDriftSummary } = useQuery(
        ['DriftVersionSummary', localStorage.getItem('selectedProject'), driftVersion],
        () => getDriftVersionSummary({
            projectId: getSelectedProject(),
            version: driftVersion || undefined,
        }),
        { refetchOnWindowFocus: false }
    );

    // Role-permission handling (spec: role-permission-handling-and-case-dualization
    // Task 5.1): per-status counts for the "Role Handling (N)" stats block chips.
    const { data: roleHandleSummary, refetch: refetchRoleSummary } = useQuery(
        ['RoleHandleSummary', localStorage.getItem('selectedProject')],
        () => getRoleHandleSummary(String(getSelectedProject())),
        { refetchOnWindowFocus: false }
    );

    // Selected version display: formal version name when the master row has
    // one (versionName || versionCode), the stable code otherwise.
    const driftVersionDisplay
        = (driftVersionOptions ?? []).find(o => o.value === driftVersion)?.name || driftVersion;

    // Compact stats-bar version meta (layout-only): "V2 · 0.1.0 · probed
    // 09-08 10:36" — formal name, stable code and the latest probe stamp of
    // the selected baseline version. Purely presentational: falls back to the
    // raw code, or renders nothing (the bar shows "All versions").
    const driftProbedAt = (() => {
        const probeTime = (driftVersionOptions ?? []).find(o => o.value === driftVersion)?.probeTime;
        if (!probeTime) return null;
        const d = new Date(probeTime);
        return Number.isNaN(d.getTime()) ? null : d;
    })();
    const driftVersionMeta = [
        driftVersionDisplay,
        driftVersion && driftVersionDisplay !== driftVersion ? driftVersion : '',
        driftProbedAt
            ? `probed ${String(driftProbedAt.getMonth() + 1).padStart(2, '0')}-${String(driftProbedAt.getDate()).padStart(2, '0')} ${String(driftProbedAt.getHours()).padStart(2, '0')}:${String(driftProbedAt.getMinutes()).padStart(2, '0')}`
            : '',
    ].filter(Boolean).join(' · ');

    // Role-permission handling (Task 5.1): block total = wall + privileged +
    // needs_human (wall_broken is an alarm surfaced on the Homepage tab).
    const roleHandleTotal
        = (roleHandleSummary?.wall ?? 0)
        + (roleHandleSummary?.privileged ?? 0)
        + (roleHandleSummary?.needs_human ?? 0);

    // Auto-select the newest baseline version once when the dropdown data
    // arrives (one-shot — clearing the dropdown afterwards is respected).
    // A URL deep-link (driftBaselineVersion from the Homepage Baseline card)
    // wins over the auto-select.
    const driftVersionAutoSelectedRef = useRef(false);
    useEffect(() => {
        if (!driftVersionAutoSelectedRef.current
            && Array.isArray(driftVersionOptions)
            && driftVersionOptions.length > 0) {
            driftVersionAutoSelectedRef.current = true;
            if (!urlDriftBaselineVersion) {
                setDriftVersion(driftVersionOptions[0].value);
            }
        }
    }, [driftVersionOptions, urlDriftBaselineVersion]);

    // 另外，确保在处理 testSuites 数据时，All Test Cases 项正确存在
    const testSuites: TestSuite[] = Array.isArray(data?.Data)
        ? data.Data.map((item: any) => ({
            id: item.Id,
            name: isAllTestCasesLibraryItem(item.Name) ? ALL_TEST_CASES_LABEL : item.Name,
            description: item.Description || '',
            caseCount: item.Count || 0,
            lastUpdated: item.BaseModifyTime || '',
            accountId: item.AccountId || '' // 添加accountId字段
        }))
        : [];

    // 在状态定义区域添加
    const [pinnedSuiteId, setPinnedSuiteId] = useState<string | null>(null);

    // 排序时确保 All Test Cases 始终在顶部
    const displayedTestSuites = useMemo(() => {
        let allSuite: TestSuite | null = null;
        const realSuites: TestSuite[] = [];

        if (data?.Data && Array.isArray(data.Data)) {
            data.Data.forEach((item: any) => {
                const suite = {
                    id: item.Id,
                    name: isAllTestCasesLibraryItem(item.Name) ? ALL_TEST_CASES_LABEL : item.Name,
                    description: item.Description || '',
                    caseCount: item.Count || 0,
                    lastUpdated: item.BaseModifyTime || '',
                    accountId: item.AccountId || ''
                };

                if (isAllTestCasesLibraryItem(item.Name)) {
                    // 标准化 ID 为 'all'，便于后续判断
                    allSuite = { ...suite, id: 'all', name: ALL_TEST_CASES_LABEL };
                } else {
                    realSuites.push(suite);
                }
            });
        }

        // 如果后端没返回 All Test Cases，兜底创建
        if (!allSuite) {
            allSuite = {
                id: 'all',
                name: ALL_TEST_CASES_LABEL,
                description: 'All test cases in this project',
                caseCount: 0,
                lastUpdated: '',
                accountId: ''
            };
        }

        const pinnedSuite = pinnedSuiteId ? realSuites.find(s => s.id === pinnedSuiteId) : null;
        const others = realSuites.filter(s => s.id !== pinnedSuiteId);

        return [allSuite, ...(pinnedSuite ? [pinnedSuite] : []), ...others];
    }, [data, pinnedSuiteId]);

    // 自动选中 All Test Cases（仅当未通过 URL 指定时）
    useEffect(() => {
        const libraryIdFromUrl = searchParams.get('libraryId');

        // 如果 URL 中没有指定 libraryId，且左侧列表已加载，且尚未选中任何项
        if (!libraryIdFromUrl && displayedTestSuites.length > 0 && !selectedTestSuiteId) {
            const allSuite = displayedTestSuites.find(suite => suite.name === ALL_TEST_CASES_LABEL);
            if (allSuite) {
                handleTestSuiteClick(allSuite);
            }
        }
    }, [searchParams, displayedTestSuites, selectedTestSuiteId]);


    // 将接口返回的数据映射为 TestSuite 类型数组
    // const testSuites: TestSuite[] = Array.isArray(data?.Data)
    //     ? data.Data.map((item: any) => ({
    //         id: item.Id,
    //         name: item.Name,
    //         description: item.Description || '',
    //         caseCount: item.Count || 0,
    //         lastUpdated: item.BaseModifyTime || ''
    //     }))
    //     : [];

    // 监听tableData变化，映射并更新testCases状态
    useEffect(() => {
        if (Array.isArray(tableData?.Data?.Data)) {
            const mappedData = tableData.Data.Data.map((item: any) => ({
                // 保持原始字段
                ...item,
                // 处理空值
                Module: item.Module || '',
                Priority: item.Priority || '',
                Precondition: item.Precondition || '',
                TestCaseDetail: item.TestCaseDetail || '',
                ExpectedResult: item.ExpectedResult || '',
                ActualResult: item.ActualResult || '',
                BaseCreateTime: item.BaseCreateTime || '',
                TestId: item.TestId || '',
                Tag: item.Tag || '',
                TestPhase: item.TestPhase || '',
                // 前端别名字段
                id: item.Id,
                name: item.TestName,
                testName: item.TestName,
                moduleName: item.Module,
                priorityLevel: item.Priority,
                preconditions: item.TestCaseDetail,
                testSteps: item.TestCaseDetail,
                expectedResults: item.ExpectedResult,
                actualResults: item.ActualResult,
                testDate: item.BaseCreateTime,
                testId: item.TestId,
            }));
            setTestCases(mappedData);
        }
    }, [tableData]);

    // 表格错误处理
    useEffect(() => {
        const libraryId = searchParams.get('libraryId');
        if (libraryId && data?.Data) {
            const selectedSuite = data.Data.find((suite: any) => suite.Id?.toString() === libraryId);
            if (selectedSuite) {
                setSelectedTestSuiteId(libraryId);
                setSelectedTestSuite({
                    id: selectedSuite.Id,
                    name: selectedSuite.Name,
                    description: selectedSuite.Description || '',
                    caseCount: selectedSuite.Count || 0,
                    lastUpdated: selectedSuite.BaseModifyTime || '',
                    accountId: selectedSuite.AccountId || '' // 添加accountId
                });
            }
        }
    }, [searchParams, data]); // 添加data作为依赖

    // 处理点击测试套件的事件
    const handleTestSuiteClick = (item: TestSuite) => {
        setCurrent(1);
        setPageSize(20);
        setSearchConditions(prev => ({
            ...prev,
            pageIndex: 1,
            pageSize: 20
        }));

        setSelectedTestSuiteId(item.id);
        sessionStorage.setItem('newselectedTestSuiteId', item.id);
        setSelectedTestSuite(item);

        // 特殊处理：如果是 All Test Cases（id === 'all'）
        if (item.id === 'all') {
            // 不传 libraryId，只传 projectId
        }

        refetchTableData();
    };

    const handleSortChange = (field: string, order: 'asc' | 'desc') => {
        setSortField(field);
        setSortOrder(order);
        // 自动触发 refetch（因为 query key 变了）
    };



    const handlePageChange = (page: number, pageSize?: number) => {
        setCurrent(page);
        if (pageSize) {
            setPageSize(pageSize);
            // 更新搜索条件中的分页参数
            setSearchConditions(prev => ({
                ...prev,
                pageSize: pageSize,
                pageIndex: page
            }));
        }
    };

    // Versioned UI-drift triage: clicking a verdict chip toggles the status
    // filter (changed = yellow / drifted = purple legacy / unchanged = green);
    // clicking the active chip again clears it. Pagination resets to page 1
    // like the other filters.
    const handleDriftStatusFilterClick = (status: 'changed' | 'drifted' | 'unchanged') => {
        setCurrent(1);
        setSearchConditions(prev => ({ ...prev, pageIndex: 1 }));
        setDriftStatusFilter(prev => (prev === status ? undefined : status));
    };

    // Role-permission handling (spec: role-permission-handling-and-case-dualization
    // Task 5.1): clicking a status chip toggles the roleHandleStatus filter
    // (same single-select + reset-to-page-1 pattern as the drift verdict chips).
    // "pending" is backend-derived (role_privileged AND detail empty/pending).
    const handleRoleHandleFilterClick = (status: 'role_wall' | 'role_privileged' | 'needs_human' | 'pending') => {
        setCurrent(1);
        setSearchConditions(prev => ({ ...prev, pageIndex: 1 }));
        setRoleHandleFilter(prev => (prev === status ? undefined : status));
    };

    // Versioned UI-drift triage: batch re-run of the filtered "changed" set.
    // Fetches the FULL filtered changed set (all pages, matching the current
    // library scope + baseline version), then reuses the existing
    // EnqueueAllForProject endpoint (enqueue-only shortcut; drift_recovery
    // remains the closed-loop orchestrator). On success jump to the existing
    // batch status page (Run Pass History) and refresh counts.
    const handleRerunChanged = async () => {
        const projectId = String(getSelectedProject() ?? '');
        if (!projectId || projectId === '0') {
            message.error('Please select a project first');
            return;
        }
        setIsRerunningChanged(true);
        try {
            const res = await getLibraryTable({
                pageSize: 10000, // single large page — matches the export flow
                pageIndex: 1,
                totalCount: 0,
                testCaseIds: [],
                projectId,
                suiteId: "",
                testId: "",
                libraryId: selectedTestSuiteId && selectedTestSuiteId !== 'all' ? String(selectedTestSuiteId) : "",
                testCaseName: "",
                module: "",
                priority: "",
                status: "",
                testDateStart: "",
                testDateEnd: "",
                runStatus: [],
                uiDriftStatus: 'changed',
                driftBaselineVersion: driftVersion || ''
            });
            const payload = (res.data as any)?.Data;
            const rows = Array.isArray(payload) ? payload : (Array.isArray(payload?.Data) ? payload.Data : []);
            const caseIds = rows.map((row: any) => String(row?.Id ?? '')).filter(Boolean);
            if (caseIds.length === 0) {
                message.info('No changed cases to re-run for this version');
                return;
            }
            // Enqueue requires an environment — resolve like the pipeline banner.
            const env = await resolveSelectedEnvironment(projectId);
            if (!env?.id) {
                message.error('No environment found for this project. Please select an environment first.');
                return;
            }
            const batchResult = await rerunDriftChangedCases({ projectId, environmentId: env.id, testCaseIds: caseIds });
            const enqueued = batchResult?.TotalEnqueued ?? 0;
            const failed = batchResult?.TotalFailed ?? 0;
            if (failed > 0 && enqueued === 0) {
                message.error(`Failed to enqueue changed cases: ${batchResult?.EnqueueMismatchReason ?? 'unknown error'}`);
            } else if (failed > 0) {
                message.warning(`Enqueued ${enqueued} changed case(s), ${failed} failed. Check backend logs for details.`);
            } else {
                message.success(`Enqueued ${enqueued} changed case(s) for re-run. AutoJob will pick them up shortly.`);
            }
            // Jump to the existing batch status page (Run Pass History).
            navigate(`/runpass?project=${projectId}`);
            refetchDriftSummary();
            refetchTableData();
        } catch (error: any) {
            message.error(`Batch re-run failed: ${error?.message || 'unknown error'}`);
        } finally {
            setIsRerunningChanged(false);
        }
    };

    const refreshData = () => {
        setCurrent(1);
        queryClient.invalidateQueries(['LibraryTable', selectedTestSuiteId, searchConditions]);
        // Versioned UI-drift triage: keep the summary counts in sync after
        // case list mutations.
        refetchDriftSummary();
        // Role-permission handling: keep the Role Handling counts in sync
        // (e.g. after a medium-confidence "待确认" case is confirmed).
        refetchRoleSummary();
    };

    // 新增：刷新全部数据（左侧列表+表格）
    const handleRefreshAll = () => {
        refetchTestSuites(); // 刷新左侧列表
        refetchTableData(); // 刷新表格数据
        refetchDriftSummary(); // 刷新UI drift版本统计
        refetchDriftVersions(); // 刷新版本下拉选项
        refetchRoleSummary(); // 刷新Role Handling统计
    };

    if (isError || isTableError) {
        return (
            <div>
                {isError && <p>Failed to load test suites: {(error as Error).message}</p>}
                {isTableError && <p>Failed to load test cases: {(error as Error).message}</p>}
            </div>
        );
    }

    // 处理搜索表单提交
    const handleSearch = (values: any) => {
        console.log('Search params:', values);
        // 转换日期格式 - 明确指定date为Date类型
        const testDate = values.testDate
            ? values.testDate.map((date: Date) => date)
            : null;

        // 更新搜索条件状态
        setSearchConditions({
            ...searchConditions,
            teststep: values.teststep || '',
            testCaseId: values.testCaseId || '',
            testCaseName: values.testCaseName || '',
            module: values.module || '',
            priority: values.priority || '',
            status: values.status || '',
            tag: values.tag || '',
            testDate: testDate,
            pageIndex: 1, // 搜索时重置到第一页
            pageSize: searchConditions.pageSize
        });

        setCurrent(1);

        // 触发表格数据查询
        refetchTableData();
    };

    // 处理搜索表单重置
    const handleReset = () => {
        console.log('Search conditions reset');
        setSearchConditions({
            teststep: '',
            testCaseId: '',
            testCaseName: '',
            module: '',
            priority: '',
            status: '',
            tag: '',
            testDate: null,
            pageSize: 20,
            pageIndex: 1
        });
        setCurrent(1);
        setPageSize(20);
        refetchTableData();
    };

    // 添加置顶处理函数
    const handlePinTestSuite = (testSuite: TestSuite) => {
        setPinnedSuiteId(testSuite.id);
    };

    // 新增：刷新左侧测试套件列表的函数
    const refreshTestSuitesList = () => {
        refetchTestSuites();
    };

    // 处理数据更新回调
    const handleDataUpdate = async (updatedData: TestCase[]) => {
        console.log('Library received updated data:', updatedData);

        // 处理被更新的测试用例
        const testCase = updatedData[0]; // 现在只会接收到单个被修改的测试用例
        if (testCase && testCase.TestPhase !== undefined) {
            try {
                const response = await createOrUpdateTest({
                    id: testCase.Id || testCase.id,
                    testPhase: testCase.TestPhase
                });

                console.log('API response:', response);

                if (response?.data?.Tag === 1) {
                    message.success('Updated successfully');
                    // 刷新表格数据以显示最新更新
                    refreshData();
                } else {
                    message.error('Update failed');
                }
            } catch (error) {
                console.error('Update failed:', error);
                message.error('Update failed');
            }
        }
    };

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
            console.log('Create test suite API params:', apiParams);

            const res = await libraryCreate(apiParams);
            if (res.data && res.data.Tag === 1) {
                message.success('Created successfully');
                closeCreateModal();
                refreshTestSuitesList();
            } else {
                message.error(res.data?.Message || 'Failed to create');
            }
        } catch (error: any) {
            message.error(`Failed to create: ${error.message || 'Unknown error'}`);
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

    // 打开创建测试套件弹框的函数
    const openCreateModal = () => {
        setIsCreateModalOpen(true);
    };

    // 删除主题 - 优化日志输出和参数处理
    const deleteTheme = (item: any) => {
        console.log('Delete theme triggered, ID:', item?.id);
        if (item?.id) {
            setIsModalOpen(true);
            setDeletingThemeId(item.id);
        } else {
            message.error('Theme ID to delete not found');
        }
    };

    // 删除操作处理
    const handleDelete = async () => {
        console.log('Executing delete, ID:', deletingThemeId);
        if (deletingThemeId) {
            try {
                const res = await deleteLibrary({ ids: deletingThemeId });
                console.log('Delete API response:', res);

                if (res.data && res.data.Tag === 1) {
                    message.success('Deleted successfully');
                    refreshTestSuitesList();

                    if (selectedTestSuiteId === deletingThemeId) {
                        setSelectedTestSuiteId(null);
                        setSelectedTestSuite(null);
                        setTestCases([]);
                        setIsDrawerVisible(false);
                    }
                } else {
                    message.error(res.data?.Message || 'Failed to delete');
                }
            } catch (error: any) {
                message.error(`Failed to delete: ${error.message || 'Unknown error'}`);
            }
        } else {
            message.error('No theme ID specified for deletion');
        }
        setIsModalOpen(false);
    };

    // 新增：处理编辑按钮点击的回调函数
    const handleOpenEditDrawer = (testSuite: TestSuite) => {
        console.log('Opening edit Drawer, ID:', testSuite.id);
        setEditTestSuite(testSuite);
        setIsDrawerVisible(true);
    };

    // 新增：处理版本切换的回调函数
    const handleVersionChange = (version: string) => {
        console.log('Version switched:', version);
        setSelectedVersion(version);
    };

    // 新增：处理MapType切换的回调函数
    const handleMapTypeChange = (mapType: number | undefined) => {
        console.log('MapType switched:', mapType);
        setSelectedMapType(mapType);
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
                console.error('Failed to fetch account info:', error);
            }
        }
    };

    // 处理SettingsDrawer的保存
    const handleSettingsSave = async (values: any) => {
        setSettingsDrawerVisible(false);
        console.log('Save settings:22222', values);

        try {
            const libraryId = selectedTestObj?.id;
            if (!libraryId) {
                message.error('No test suite selected. Cannot save settings');
                return;
            }

            const requestParams = {
                ...values,
                libraryId,
                projectId: getSelectedProject()
            };

            const response = await saveAccountCreate(requestParams);
            if (response.data && response.data.Tag === 1) {
                message.success('Settings saved successfully');
                refetchTestSuites();
                refetchTableData();
            } else {
                message.error(response.data?.Message || 'Failed to save settings');
            }
        } catch (error: any) {
            console.error('Failed to save settings:', error);
            message.error(error.message || 'Failed to save settings. Please retry');
        }
    }



    return (
        <div className="library-page">
            {/* 仅左右两栏在横向 Flex 内，避免 Modal/Drawer 参与同一行导致左侧无法按交叉轴拉满 */}
            <Flex className="library" align="stretch">
                <div className="leftPanel">
                    <SidebarPanel
                        testSuites={displayedTestSuites}
                        loading={isLoading}
                        onTestSuiteClick={handleTestSuiteClick}
                        selectedId={selectedTestSuiteId}
                        onOpenCreateModal={openCreateModal}
                        onDeleteClick={deleteTheme}
                        onPinTestSuite={handlePinTestSuite}
                        onOpenEditDrawer={handleOpenEditDrawer}
                    />
                </div>
                <div className="rightPanel">
                    {/* 搜索面板 - 传递重置回调 */}
                    <SearchPanel
                        testSuites={testSuites}
                        loading={isLoading}
                        initialTag={urlTag}
                        onSearch={handleSearch}
                        onReset={handleReset} // 新增：传递重置回调
                    />

                    {/* Versioned UI-drift triage + Role-permission handling stats bar
                       (specs: versioned-baseline-drift-triage / role-permission-handling-
                       and-case-dualization Task 5.1). Compacted from two stacked KPI card
                       rows into ONE slim bar so the case list below keeps the remaining
                       height: left version picker + resolved version meta, right two
                       groups of small clickable chips (drift verdicts | role-handling
                       statuses) separated by dividers. Click-to-filter, URL deep-links,
                       the conditional Batch Re-run and the distortion hint keep their
                       previous behavior — only the visual footprint shrank. */}
                    <div className="uiDriftChips">
                        <div className="uiDriftBarLeft">
                            <span className="uiDriftBarTitle">Drift / Role Handling</span>
                            <AutoComplete
                                value={driftVersion}
                                options={driftVersionOptions ?? []}
                                onChange={(value: string) => {
                                    setDriftVersion((value ?? '').trim());
                                    setCurrent(1);
                                    setSearchConditions(prev => ({ ...prev, pageIndex: 1 }));
                                }}
                                placeholder="All versions"
                                allowClear
                                filterOption={false}
                                size="small"
                                style={{ width: 150 }}
                            />
                            <span className="uiDriftBarVersion" title={driftVersionMeta || 'All versions'}>
                                {driftVersionMeta || 'All versions'}
                            </span>
                        </div>
                        <span className="uiDriftBarDivider" />
                        <div className="uiDriftChipGroup">
                            <div
                                className={`uiDriftChip uiDriftChipChanged${driftStatusFilter === 'changed' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleDriftStatusFilterClick('changed')}
                            >
                                <span className="kpiLabel">{driftVersion ? `${driftVersionDisplay} Changed` : 'Changed'}</span>
                                <span className="kpiValue">{driftSummary?.changed ?? 0}</span>
                            </div>
                            <div
                                className={`uiDriftChip uiDriftChipUnchanged${driftStatusFilter === 'unchanged' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleDriftStatusFilterClick('unchanged')}
                            >
                                <span className="kpiLabel">Unchanged</span>
                                <span className="kpiValue">{driftSummary?.unchanged ?? 0}</span>
                            </div>
                            {/* Legacy mask-source verdicts (UiDriftStatus = "drifted"): shown
                               as their own purple chip so the pre-versioning recovery rows
                               stay visible/filterable without blurring the versioned
                               changed/unchanged semantics. */}
                            <div
                                className={`uiDriftChip uiDriftChipDrifted${driftStatusFilter === 'drifted' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleDriftStatusFilterClick('drifted')}
                                title="Pre-versioning verdicts (UiDriftStatus='drifted') awaiting re-check against the current baseline. Changed/Unchanged come from the versioned diff — the two buckets do not overlap."
                            >
                                <span className="kpiLabel">Legacy Drift</span>
                                <span className="kpiValue">{driftSummary?.drifted ?? 0}</span>
                            </div>
                        </div>
                        <span className="uiDriftBarDivider" />
                        <div className="uiDriftChipGroup">
                            <span className="uiDriftGroupLabel">Role Handling ({roleHandleTotal})</span>
                            <div
                                className={`uiDriftChip uiDriftChipWall${roleHandleFilter === 'role_wall' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleRoleHandleFilterClick('role_wall')}
                            >
                                <span className="kpiLabel">Wall</span>
                                <span className="kpiValue">{roleHandleSummary?.wall ?? 0}</span>
                            </div>
                            <div
                                className={`uiDriftChip uiDriftChipPrivileged${roleHandleFilter === 'role_privileged' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleRoleHandleFilterClick('role_privileged')}
                            >
                                <span className="kpiLabel">Privileged</span>
                                <span className="kpiValue">{roleHandleSummary?.privileged ?? 0}</span>
                            </div>
                            <div
                                className={`uiDriftChip uiDriftChipNeedsHuman${roleHandleFilter === 'needs_human' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleRoleHandleFilterClick('needs_human')}
                            >
                                <span className="kpiLabel">Needs Human</span>
                                <span className="kpiValue">{roleHandleSummary?.needs_human ?? 0}</span>
                            </div>
                            {/* Medium-confidence privileged clones awaiting confirmation
                               (待确认): backend-derived bucket (role_privileged AND
                               RoleHandleDetail empty/"pending") — a SUBSET of
                               Privileged, not additive to the group total. */}
                            <div
                                className={`uiDriftChip uiDriftChipPending${roleHandleFilter === 'pending' ? ' uiDriftChipSelected' : ''}`}
                                onClick={() => handleRoleHandleFilterClick('pending')}
                            >
                                <span className="kpiLabel">Pending</span>
                                <span className="kpiValue">{roleHandleSummary?.pending ?? 0}</span>
                            </div>
                        </div>
                        {driftStatusFilter === 'changed' && (
                            <div className="uiDriftRerunBar">
                                <Button
                                    size="small"
                                    type="primary"
                                    icon={<RedoOutlined />}
                                    loading={isRerunningChanged}
                                    onClick={handleRerunChanged}
                                >
                                    Batch Re-run
                                </Button>
                                <span className="uiDriftRerunHint">
                                    Re-enqueue the filtered changed set only
                                </span>
                            </div>
                        )}
                        {driftSummary?.version_distortion && (
                            <div className="uiDriftDistortionHint">
                                ⚠ Code changed but version not updated
                            </div>
                        )}
                    </div>

                    {/* Legacy Drift filter active → show the page-level change
                       reasons recorded by the last census diff (read-only, no
                       re-probe): per page, which elements were Added/Removed/
                       Changed and why the legacy drifted verdicts exist. */}
                    {driftStatusFilter === 'drifted' && (
                        <UiDriftReasons
                            projectId={String(getSelectedProject() ?? '')}
                            style={{ marginBottom: 12 }}
                        />
                    )}

                    {/* 主表格区域 - 传递加载状态 */}
                    <div className="main">

                        <TestCaseTable
                            refreshTestSuites={refreshTestSuitesList}
                            data={testCases}
                            loading={isTableLoading || isFetching} // 新增：显示数据获取状态
                            total={tableData?.total || 0}
                            pageSize={pageSize}
                            current={current}
                            onChangePage={handlePageChange}
                            refresh={refreshData}
                            testSuites={testSuites}
                            selectedTestObj={editTestSuite || selectedTestObj}
                            onOpenSettingsDrawer={openSettingsDrawer}
                            isDrawerVisible={isDrawerVisible}
                            onToggleDrawer={setIsDrawerVisible}
                            suiteOptions={suiteOptions}
                            editTestSuite={editTestSuite}
                            selectedTestSuiteId={selectedTestSuiteId}
                            showWarningIcon={selectedTestObj?.accountId === '0'}
                            onDataUpdate={handleDataUpdate}
                            selectedVersion={selectedVersion}
                            selectedMapType={selectedMapType}
                            onVersionChange={handleVersionChange}
                            onMapTypeChange={handleMapTypeChange}
                            onRefreshAll={handleRefreshAll} // 新增：传递刷新回调
                            onSortChange={handleSortChange}

                        />
                    </div>
                </div>
            </Flex>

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

            {/* 删除确认框 */}
            <CustomModal
                visible={isModalOpen}
                title="Delete Confirmation"
                content="Are you sure you want to delete this project? All Test Cases suites will be removed."
                onCancel={() => setIsModalOpen(false)}
                onConfirm={handleDelete}
            />

            {/* 设置按钮 */}
            <SettingDrawer
                visible={settingsDrawerVisible}
                onClose={() => setSettingsDrawerVisible(false)}
                onSave={handleSettingsSave}
                initialValues={drawerInitialValues as DrawerFormValues}
                onUpload={() => {
                    message.success('File uploaded successfully');
                    refetchTestSuites();
                }}
                onDownload={() => {
                    message.success('File downloaded successfully');
                }}
            />
        </div>
    );
};

export default Library;