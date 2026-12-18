import { useState, useCallback, useEffect } from 'react';
import { message } from 'antd';
import { useSearchParams, useNavigate } from 'react-router-dom';
import type { Key } from 'react';
import dayjs from 'dayjs';
import * as XLSX from 'xlsx';
import type { PreprocessInfo } from '@/types/suite';
import {
    createTestCaseRunBatch,
    createTestCaseRun,
    lockTestCaseQuery,
    suiteDeleteTestCase,
    unLock,
    addTestCaseToSuiteFromLibrary,
    createOrUpdateTest,
    GetSuiteTestCasePageListWithTestStep,
    SaveFormWithSelectedCases,
    getBatchRunList,
} from '@/api/projectApi';
import type { TestCase, SuiteItem, SearchFilters, PaginationState, RowSelection } from '../types';
import { getSelectedProject } from '../types';
import { buildCaseDetailUrl } from '@/utils/routeContext';

interface UseTestCaseActionsParams {
    activeKey: SuiteItem | string;
    urlSuiteId: string | null;
    environmentId: string;
    testCases: TestCase[];
    pagination: PaginationState;
    searchFilters: SearchFilters;
    selectedMapType: number | undefined;
    currentSuiteName: string;
    fetchTestCases: (suiteId: string) => Promise<void>;
    refreshTestCaseList: () => Promise<void>;
    refetchSuiteList: () => void;
    setIsAccordionExpanded: (v: boolean) => void;
    refetchQueueData: () => void;
    updateTestCaseAutomationLocally: (id: string, val: number) => void;
    updateTestCaseRunStatusLocally: (ids: string[]) => void;
    runFromStart?: boolean;
}

export function useTestCaseActions(params: UseTestCaseActionsParams) {
    const {
        activeKey, urlSuiteId, environmentId, testCases,
        pagination, searchFilters, selectedMapType, currentSuiteName,
        fetchTestCases, refreshTestCaseList,
        setIsAccordionExpanded, refetchQueueData, updateTestCaseRunStatusLocally,
        runFromStart,
    } = params;

    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const [selectedRowKeys, setSelectedRowKeys] = useState<Key[]>([]);
    const [batchRunId, setBatchRunId] = useState<string | null>(null);
    const [preprocessInfo, setPreprocessInfo] = useState<PreprocessInfo | null>(null);
    const [isBatchRunning, setIsBatchRunning] = useState(false);

    useEffect(() => {
        const fetchLatestBatchRunId = async () => {
            const projectId = getSelectedProject();
            if (!projectId || !environmentId) return;
            try {
                const res = await getBatchRunList({
                    ProjectId: projectId,
                    EnvironmentId: environmentId,
                });
                const list = res?.data?.Data || [];
                if (list.length > 0) {
                    const latest = list.reduce((prev: any, curr: any) =>
                        (curr.BatchRunId > prev.BatchRunId) ? curr : prev
                    );
                    setBatchRunId(String(latest.BatchRunId));
                }
            } catch {
                setBatchRunId(null);
            }
        };
        fetchLatestBatchRunId();
    }, [environmentId]);

    useEffect(() => {
        setPreprocessInfo(null);
    }, [urlSuiteId, typeof activeKey === 'object' ? activeKey?.Id : activeKey]);

    const getEffectiveSuiteId = (): string => {
        if (typeof activeKey === 'object' && activeKey?.Id) return activeKey.Id;
        return urlSuiteId || '';
    };

    const rowSelection: RowSelection<TestCase> = {
        selectedRowKeys,
        onChange: (keys: Key[]) => setSelectedRowKeys(keys),
        type: 'checkbox',
    };

    const handleRowClick = useCallback((record: TestCase) => ({
        onClick: (e: React.MouseEvent) => {
            const target = e.target as HTMLElement;
            if (target.closest('.ant-dropdown-trigger') || target.closest('.ant-dropdown') || target.closest('.ant-dropdown-menu')) {
                return;
            }
            setSelectedRowKeys(prev => prev.includes(record.Id) ? prev.filter(k => k !== record.Id) : [...prev, record.Id]);
        },
    }), []);

    const handleRunSingle = useCallback(async (testCaseId: string) => {
        try {
            const res = await createTestCaseRun({ TestCaseId: testCaseId, environmentId });
            if (res.data?.Tag === 1) {
                const runResult = res.data.Data;
                if (runResult?.PreprocessInfo) {
                    setPreprocessInfo(runResult.PreprocessInfo);
                }
                message.success('Test case started running');
                refreshTestCaseList();
                refetchQueueData();
            } else {
                message.error(res.data?.Message || 'Failed to start test');
            }
        } catch (error: any) {
            message.error(`Failed to start test: ${error.message || 'Unknown error'}`);
        }
    }, [environmentId, refreshTestCaseList, refetchQueueData]);

    const handleRunBatch = useCallback(async () => {
        if (runFromStart) {
            if (!testCases || testCases.length === 0) {
                message.error('当前 Suite 无测试用例');
                return;
            }
            const suiteId = getEffectiveSuiteId();
            if (!suiteId) {
                message.error('SuiteId is missing');
                return;
            }
            if (!environmentId) {
                message.error('EnvironmentId is missing');
                return;
            }
            try {
                setIsBatchRunning(true);
                /* P8-Fix: RFS 模式用 createTestCaseRunBatch 一次性入队，替代串行 createTestCaseMonitorRun 循环。
                 * 之前 for 循环逐个 await createTestCaseMonitorRun，每个 case 要等前一个完成，
                 * suite case 多时前端阻塞 + 后端 PreExec_StandardizeSteps 串行 LLM 调用导致"卡住"。
                 * 现在后端 CreateTestCaseRunBatch 已支持 IsRunFromStart 字段（P5+P6+P7），
                 * 一次性入队 suite 下所有 case 并标记 RFS，AutoJob 并发调度。 */
                const testCaseIds = testCases.filter(tc => tc.Id).map(tc => String(tc.Id));
                const res = await createTestCaseRunBatch({
                    SuiteId: suiteId,
                    TestCaseIds: testCaseIds,
                    EnvironmentId: String(environmentId),
                    ProjectId: String(getSelectedProject() || ''),
                    IsRunFromStart: true,
                });
                if (res.data?.Tag === 1) {
                    const runResult = res.data.Data;
                    if (runResult?.PreprocessInfo) {
                        setPreprocessInfo(runResult.PreprocessInfo);
                    }
                    message.success(`Run From Start 已启动: BatchGuid=${runResult?.RunBatchGuid || ''}`);
                } else {
                    message.error(`Run From Start 启动失败: ${res.data?.Message || '未知错误'}`);
                }
                setIsAccordionExpanded(true);
                refetchQueueData();
                setIsBatchRunning(false);
            } catch (error: any) {
                setIsBatchRunning(false);
                message.error(`批量 Run From Start 失败: ${error.message || '未知错误'}`);
            }
            return;
        }

        if (selectedRowKeys.length === 0) {
            message.error('Please select test cases to run');
            return;
        }

        const selectedTestCases = testCases.filter(item => selectedRowKeys.includes(item.Id));
        const hasManual = selectedTestCases.some(item => item.IsAutomation === 0 || item.IsAutomation === undefined);
        if (hasManual) {
            message.error('Selected test cases contain Manual cases, cannot batch run');
            return;
        }

        try {
            setIsBatchRunning(true);
            SaveFormWithSelectedCases({
                Id: 0,
                ProjectId: getSelectedProject(),
                ParallelRuntimeEnvironment: 1,
                RetentionTime: 24,
                EnvironmentId: environmentId,
                TestingPhase: 1,
                SiteRepleaseVersion: 'v1.0',
                RunStatus: 0,
                SelectedTestCaseIds: selectedRowKeys.join(',')
            }).then((res) => {
                if (res?.data?.Tag === 1 && res?.data?.Data) {
                    setBatchRunId(res.data.Data);
                }
            }).catch(() => {});

            const res = await createTestCaseRunBatch({
                suiteId: getEffectiveSuiteId() || undefined,
                testCaseIds: selectedRowKeys,
                environmentId,
                projectId: getSelectedProject(),
            });
            if (res.data?.Tag === 1) {
                const runResult = res.data.Data;
                if (runResult?.PreprocessInfo) {
                    setPreprocessInfo(runResult.PreprocessInfo);
                }
                message.success(`Started running ${selectedRowKeys.length} test case(s)`);
                setIsAccordionExpanded(true);
                refetchQueueData();
                updateTestCaseRunStatusLocally(selectedRowKeys as string[]);
            } else {
                message.error(res.data?.Message || 'Failed to start batch test');
            }
            setIsBatchRunning(false);
        } catch (error: any) {
            setIsBatchRunning(false);
            message.error(`Failed to start batch test: ${error.message || 'Unknown error'}`);
        }
    }, [selectedRowKeys, testCases, environmentId, activeKey, urlSuiteId, setIsAccordionExpanded, refetchQueueData, refreshTestCaseList, runFromStart]);

    const handleLockScript = useCallback(async (testCaseId: string, isLocked: boolean) => {
        try {
            const suiteId =
                activeKey && typeof activeKey === 'object' && 'Id' in activeKey
                    ? String(activeKey.Id)
                    : urlSuiteId || '';
            if (!suiteId) {
                message.error('suiteId is required');
                return;
            }
            const { data } = await (isLocked
                ? unLock({ testCaseId, environmentId, suiteId })
                : lockTestCaseQuery({ testCaseId, environmentId, suiteId }));

            if (data?.Tag !== 1) throw new Error(data?.Message || 'Operation failed');

            message.success(isLocked ? 'Unlocked successfully' : 'Locked successfully');
            await refreshTestCaseList();
        } catch (error: any) {
            message.error(`Operation failed: ${error.message || 'Unknown error'}`);
        }
    }, [environmentId, activeKey, urlSuiteId, refreshTestCaseList]);

    const handleLockScripts = useCallback(async () => {
        if (selectedRowKeys.length === 0) {
            message.error('Please select test cases to lock first');
            return;
        }
        if (selectedRowKeys.length > 1) {
            message.error('Only one item can be selected');
            return;
        }
        try {
            const suiteId =
                activeKey && typeof activeKey === 'object' && 'Id' in activeKey
                    ? String(activeKey.Id)
                    : urlSuiteId || '';
            if (!suiteId) {
                message.error('suiteId is required');
                return;
            }
            const res = await lockTestCaseQuery({ environmentId, testCaseId: selectedRowKeys[0], suiteId });
            if (res.data?.Tag !== 1) {
                message.error(res.data?.Message || 'Failed to lock test');
                return;
            }
            message.success('Locked successfully');
            await refreshTestCaseList();
        } catch (error: any) {
            message.error(`Failed to lock test: ${error.message || 'Unknown error'}`);
        }
    }, [selectedRowKeys, environmentId, activeKey, urlSuiteId, refreshTestCaseList]);

    const handleDeleteScript = useCallback(async () => {
        if (selectedRowKeys.length === 0) {
            message.error('Please select test cases to delete first');
            return;
        }
        const suiteId = getEffectiveSuiteId();
        if (!suiteId) {
            message.error('Please select a test suite first');
            return;
        }
        try {
            const res = await suiteDeleteTestCase({ ids: selectedRowKeys.join(','), suiteId });
            if (res.data?.Tag !== 1) {
                message.error(res.data?.Message || 'Delete failed');
                return;
            }
            message.success('Deleted successfully');
            const id = getEffectiveSuiteId();
            if (id) fetchTestCases(id);
            setSelectedRowKeys([]);
        } catch (error: any) {
            message.error(`Delete failed: ${error.message || 'Unknown error'}`);
        }
    }, [selectedRowKeys, searchParams, fetchTestCases, activeKey, urlSuiteId]);

    const handleBatchAddToSuite = useCallback(async (values: any) => {
        if (selectedRowKeys.length === 0) {
            message.error('Please select test cases to associate');
            return;
        }
        try {
            const res = await addTestCaseToSuiteFromLibrary({
                testCaseIds: selectedRowKeys,
                targetsuiteId: values.libraryIds,
            });
            if (res?.data.Tag !== 1) throw new Error(res.data.message || 'Failed to add test cases');
            message.success(`Added ${selectedRowKeys.length} test case(s) to selected suite`);
        } catch (error: any) {
            message.error(`Operation failed: ${error.message || 'Unknown error'}`);
        }
    }, [selectedRowKeys]);

    const handleCreateTestCase = useCallback(async (values: any) => {
        try {
            const priorityValue = values.priority ? parseInt(values.priority, 10) : undefined;
            const tagValue = Array.isArray(values.testCaseTag) ? values.testCaseTag[0] : '';
            const testSteps = Array.isArray(values.testSteps) ? values.testSteps[0] : values.testSteps || '';
            const projectString = localStorage.getItem('selectedProject');
            const selectedProject = projectString ? JSON.parse(projectString) : null;
            const currentSuiteId = getEffectiveSuiteId();

            const apiData = {
                testId: values.testCaseId,
                testName: values.testCaseName,
                module: values.module,
                role: values.role,
                priority: priorityValue,
                tag: tagValue,
                testCaseDetail: testSteps,
                preconditions: values.precondition || '',
                expectedResult: values.expectedResults,
                projectId: selectedProject,
                suiteId: currentSuiteId,
                newCreate: 0,
                knowledge: values.knowledge || '',
            };

            const response = await createOrUpdateTest(apiData);

            if (response?.data?.Tag === 1) {
                message.success('Test case created successfully');
                const newTestCaseId = response.data.Data;
                if (newTestCaseId) {
                    navigate(buildCaseDetailUrl({
                        caseId: newTestCaseId,
                        projectId: selectedProject,
                        suiteId: currentSuiteId,
                        environmentId,
                        page: pagination.current > 1 ? pagination.current : undefined,
                        pageSize: pagination.pageSize,
                        testCaseName: searchFilters.testCaseName,
                        testCaseId: searchFilters.testCaseId,
                        module: searchFilters.module,
                        priority: searchFilters.priority,
                        status: searchFilters.status,
                        isAutomation: searchFilters.isAutomation,
                        libraryId: searchFilters.libraryId,
                        mapType: selectedMapType,
                    }));
                } else {
                    const id = getEffectiveSuiteId();
                    if (id) fetchTestCases(id);
                }
                return true;
            } else {
                message.error(response?.data?.Message || 'Creation failed');
                return false;
            }
        } catch (error) {
            console.error('创建测试用例失败:', error);
            message.error('Creation failed, please retry');
            return false;
        }
    }, [navigate, pagination, searchFilters, selectedMapType, activeKey, urlSuiteId, fetchTestCases]);

    const handleExcel = useCallback(async () => {
        const currentSuiteId = getEffectiveSuiteId();
        if (!currentSuiteId) {
            message.warning('Please select a test suite first');
            return;
        }
        message.loading({ content: 'Exporting data...', key: 'export' });
        try {
            const exportParams = {
                pageSize: 999, pageIndex: 1, sort: 'Id', sortType: 'desc', totalCount: 0, testCaseIds: [],
                testId: searchFilters.testCaseId || '', projectId: getSelectedProject(), suiteId: currentSuiteId,
                teststep: searchFilters.teststep || '', testCaseName: searchFilters.testCaseName || '',
                isAutomation: searchFilters.isAutomation || '', module: searchFilters.module || '',
                priority: searchFilters.priority || '', status: searchFilters.status || '',
                testDateStart: searchFilters.testDateStart || '', testDateEnd: searchFilters.testDateEnd || '',
                runResult: searchFilters.runResult || '', libraryId: searchFilters.libraryId || '',
                ...(searchFilters.IsLockQuery && { IsLockQuery: searchFilters.IsLockQuery }),
                mapType: selectedMapType, environmentId,
            };
            const response = await GetSuiteTestCasePageListWithTestStep(exportParams);
            if (response?.data?.Data && response.data.Data.length > 0) {
                exportToExcel(response.data.Data, currentSuiteName);
                message.success({ content: `Export successful, ${response.data.Data.length} record(s) exported`, key: 'export' });
            } else {
                message.warning({ content: 'No data to export', key: 'export' });
            }
        } catch (error: any) {
            message.error({ content: error.message || 'Export failed, please retry', key: 'export' });
        }
    }, [searchFilters, selectedMapType, environmentId, currentSuiteName, activeKey, urlSuiteId]);

    const refreshBatchRunId = useCallback(async () => {
        const projectId = getSelectedProject();
        if (!projectId || !environmentId) {
            setBatchRunId(null);
            return;
        }
        try {
            const res = await getBatchRunList({
                ProjectId: projectId,
                EnvironmentId: environmentId,
            });
            const list = res?.data?.Data || [];
            if (list.length > 0) {
                const latest = list.reduce((prev: any, curr: any) =>
                    (curr.BatchRunId > prev.BatchRunId) ? curr : prev
                );
                setBatchRunId(String(latest.BatchRunId));
            } else {
                setBatchRunId(null);
            }
        } catch {
            setBatchRunId(null);
        }
    }, [environmentId]);

    const resetBatchRunId = useCallback(() => {
        refreshBatchRunId();
    }, [refreshBatchRunId]);

    const getRowClassName = useCallback((record: TestCase) => {
        return record.NewCreate === 0 ? 'new-create-row' : '';
    }, []);

    return {
        selectedRowKeys,
        setSelectedRowKeys,
        rowSelection,
        handleRowClick,
        handleRunSingle,
        handleRunBatch,
        isBatchRunning,
        handleLockScript,
        handleLockScripts,
        handleDeleteScript,
        handleBatchAddToSuite,
        handleCreateTestCase,
        handleExcel,
        getRowClassName,
        batchRunId,
        resetBatchRunId,
        preprocessInfo,
    };
}

function exportToExcel(data: TestCase[], suiteName: string) {
    if (!data || data.length === 0) return;

    const fieldMap = [
        { header: 'Test Case ID', key: 'TestId' },
        { header: 'Knowledge', key: 'Knowledge' },
        { header: 'Tag', key: 'Tag' },
        { header: 'Test Case Name', key: 'TestName' },
        { header: 'Status', key: 'RunStatus' },
        { header: 'Run Result', key: 'RunResult' },
        { header: 'Test Steps', key: 'TestCaseDetail' },
        { header: 'Expected Result', key: 'ExpectedResult' },
        { header: 'Actual Result', key: 'ActualResult' },
        { header: 'Test Phase', key: 'TestPhase' },
        { header: 'Module', key: 'Module' },
        { header: 'Priority', key: 'Priority' },
        { header: 'Role', key: 'Role' },
        { header: 'Preconditions', key: 'Preconditions' },
        { header: 'Start Run Time', key: 'StartRunTime' },
        { header: 'End Run Time', key: 'EndRunTime' },
        { header: 'Is Automation', key: 'IsAutomation' },
        { header: 'Is Lock Query', key: 'IsLockQuery' },
        { header: 'Map Type', key: 'MapType' },
    ];

    const STATUS_MAP: Record<number, string> = { 0: 'Not Run', 1: 'Queued', 2: 'Running', 3: 'Finished', 4: 'Deferred' };
    const RESULT_MAP: Record<number, string> = { 0: 'Pending', 1: 'Pass', 2: 'Fail', 3: 'Cancelled' };
    const PRIORITY_MAP: Record<number, string> = { 1: 'High', 2: 'Medium', 3: 'Low' };
    const AUTO_MAP: Record<number, string> = { 0: 'Manual', 1: 'Automation', 2: 'Partial-automation' };
    const MAP_TYPE_MAP: Record<number, string> = { 0: 'Update', 1: 'Delete', 2: 'New Create' };
    const HTML_FIELDS = new Set(['TestCaseDetail', 'ExpectedResult', 'ActualResult', 'Preconditions']);

    const excelData = data.map(item => {
        const row: any = {};
        fieldMap.forEach(field => {
            let value: any = item[field.key as keyof TestCase] || '';
            const numVal = parseInt(value as string, 10);

            if (field.key === 'RunStatus') value = STATUS_MAP[numVal] ?? value;
            else if (field.key === 'RunResult') value = RESULT_MAP[numVal] ?? value;
            else if (field.key === 'Priority') value = PRIORITY_MAP[numVal] ?? value;
            else if (field.key === 'IsAutomation') value = AUTO_MAP[numVal] ?? value;
            else if (field.key === 'IsLockQuery') value = value ? 'Locked' : 'Unlocked';
            else if (field.key === 'MapType') value = MAP_TYPE_MAP[numVal] ?? value;

            if (typeof value === 'string' && HTML_FIELDS.has(field.key)) {
                value = value.replace(/<[^>]*>/g, '').replace(/[\n\r]/g, ' ');
            }
            if (typeof value === 'boolean') value = value ? 'Yes' : 'No';

            row[field.header] = value;
        });
        return row;
    });

    const wb = XLSX.utils.book_new();
    const ws = XLSX.utils.json_to_sheet(excelData);
    ws['!cols'] = [
        { wch: 20 }, { wch: 30 }, { wch: 15 }, { wch: 15 }, { wch: 15 }, { wch: 50 },
        { wch: 40 }, { wch: 40 }, { wch: 20 }, { wch: 15 }, { wch: 10 }, { wch: 15 },
        { wch: 30 }, { wch: 20 }, { wch: 20 }, { wch: 15 }, { wch: 15 }, { wch: 15 },
    ];
    const sheetName = suiteName.length > 30 ? suiteName.substring(0, 30) : suiteName;
    XLSX.utils.book_append_sheet(wb, ws, sheetName || 'Test Cases');
    const timestamp = dayjs().format('YYYYMMDD_HHmmss');
    const safeSuiteName = suiteName.replace(/[^\w\u4e00-\u9fa5]/g, '_');
    XLSX.writeFile(wb, `test_cases_${safeSuiteName}_${timestamp}.xlsx`);
}
