import { useState, useEffect, useCallback } from 'react';
import { message } from 'antd';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { getSuitTable } from '@/api/projectApi';
import type { TestCase, SearchFilters, PaginationState, SuiteItem } from '../types';
import { DEFAULT_SEARCH_FILTERS, getSelectedProject } from '../types';
import { mergeSearchParams, ROUTE_PARAM_KEYS } from '@/utils/routeContext';

const LOCKED_SCRIPT_CASES_KEY = 'lockedScriptCasesFilter';

const getPersistedLockedSearch = (): boolean =>
    sessionStorage.getItem(LOCKED_SCRIPT_CASES_KEY) === 'true';

const persistLockedSearch = (isLocked: boolean) => {
    if (isLocked) {
        sessionStorage.setItem(LOCKED_SCRIPT_CASES_KEY, 'true');
    } else {
        sessionStorage.removeItem(LOCKED_SCRIPT_CASES_KEY);
    }
};

interface UseTestCaseListParams {
    activeKey: SuiteItem | string;
    urlSuiteId: string | null;
    environmentId: string;
    selectedMapType: number | undefined;
}

export function useTestCaseList({ activeKey, urlSuiteId, environmentId, selectedMapType }: UseTestCaseListParams) {
    const location = useLocation();
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();

    const [testCases, setTestCases] = useState<TestCase[]>([]);
    const [searchFilters, setSearchFilters] = useState<SearchFilters>(() => {
        const filters = { ...DEFAULT_SEARCH_FILTERS };
        filters.testCaseId = searchParams.get('testCaseId') || '';
        filters.testCaseName = searchParams.get('testCaseName') || '';
        filters.module = searchParams.get('module') || '';
        filters.priority = searchParams.get('priority') || '';
        filters.teststep = searchParams.get('teststep') || '';
        filters.status = searchParams.get('status') || '';
        filters.testDateStart = searchParams.get('testDateStart') || '';
        filters.testDateEnd = searchParams.get('testDateEnd') || '';
        filters.runResult = searchParams.get('runResult') || '';
        filters.libraryId = searchParams.get('libraryId') || '';
        filters.isAutomation = searchParams.get('isAutomation') || '';
        if (getPersistedLockedSearch()) {
            filters.IsLockQuery = true;
        }
        if (searchParams.get('locked') === 'true') {
            filters.IsLockQuery = true;
            persistLockedSearch(true);
        }
        return filters;
    });
    const [sortInfo, setSortInfo] = useState<{ sort: string; sortType: 'asc' | 'desc' }>({
        sort: 'Id',
        sortType: 'desc',
    });
    const [pagination, setPagination] = useState<PaginationState>(() => {
        const url = new URL(window.location.href);
        const page = parseInt(url.searchParams.get('page') || '1', 10);
        const pageSize = parseInt(url.searchParams.get('pageSize') || url.searchParams.get('size') || '10', 10);
        return { current: page, pageSize, total: 0 };
    });
    // P-Fix-SuiteFullTextSearch (2026-09-15): server-side full-text keyword for
    // the suite page search box. Previously the box only filtered the CURRENT
    // PAGE rows client-side, so a fragment like "94cd08" that lived on another
    // page showed "No data" even though the backend search works. Applied via
    // onSearch (Enter / button); kept in URL so refresh restores the context.
    const [keyword, setKeywordState] = useState<string>(() => searchParams.get('keyword') || '');
    const [searchLoading, setSearchLoading] = useState(false);

    const getEffectiveSuiteId = useCallback((): string => {
        if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) return activeKey.Id;
        if (urlSuiteId) return urlSuiteId;
        return '';
    }, [activeKey, urlSuiteId]);

    const updateUrlParams = useCallback((values: Record<string, unknown>) => {
        const nextParams = mergeSearchParams(location.search, values);
        const nextSearch = nextParams.toString();
        if (nextSearch !== searchParams.toString()) {
            navigate(`${location.pathname}?${nextSearch}`, { replace: true });
        }
    }, [location.pathname, location.search, navigate, searchParams]);

    const fetchTestCases = useCallback(async (suiteId: string) => {
        if (!suiteId) {
            setTestCases([]);
            return;
        }

        setSearchLoading(true);
        const projectId = getSelectedProject();

        try {
            const queryParams = {
                pageSize: pagination.pageSize,
                pageIndex: pagination.current,
                sort: sortInfo.sort,
                sortType: sortInfo.sortType,
                totalCount: 0,
                testCaseIds: [],
                testId: searchFilters.testCaseId || searchParams.get('testCaseId') || '',
                projectId,
                suiteId,
                teststep: searchFilters.teststep || searchParams.get('teststep') || '',
                testCaseName: searchFilters.testCaseName || searchParams.get('testCaseName') || '',
                isAutomation: searchFilters.isAutomation || searchParams.get('isAutomation') || '',
                module: searchFilters.module || searchParams.get('module') || '',
                priority: searchFilters.priority || searchParams.get('priority') || '',
                status: searchFilters.status || searchParams.get('status') || '',
                testDateStart: searchFilters.testDateStart || searchParams.get('testDateStart') || '',
                testDateEnd: searchFilters.testDateEnd || searchParams.get('testDateEnd') || '',
                runResult: searchFilters.runResult || '',
                libraryId: searchFilters.libraryId || searchParams.get('libraryId') || '',
                ...(searchFilters.IsLockQuery && { IsLockQuery: searchFilters.IsLockQuery }),
                keyword,
                mapType: selectedMapType,
                environmentId,
            };

            const backendData = await getSuitTable(queryParams);

            if (backendData?.data?.Data) {
                setTestCases(backendData.data.Data);
                const totalCount = backendData.data.Total || backendData.data.TotalCount || 0;
                setPagination(prev => ({
                    ...prev,
                    total: totalCount,
                    current: Math.min(prev.current, Math.ceil(totalCount / prev.pageSize) || 1),
                }));
            } else {
                setTestCases([]);
            }
        } catch (err) {
            console.error('获取测试用例失败:', err);
            message.error('获取测试用例失败');
            setTestCases([]);
        } finally {
            setSearchLoading(false);
        }
    }, [pagination.pageSize, pagination.current, sortInfo, searchFilters, selectedMapType, environmentId, searchParams, keyword]);

    const refreshTestCaseList = useCallback(async () => {
        const suiteId = getEffectiveSuiteId();
        if (suiteId) await fetchTestCases(suiteId);
    }, [getEffectiveSuiteId, fetchTestCases]);

    // Unified data fetching effect (replaces the dual-effect bug)
    useEffect(() => {
        const suiteId = getEffectiveSuiteId();
        if (suiteId) {
            const timer = setTimeout(() => fetchTestCases(suiteId), 300);
            return () => clearTimeout(timer);
        } else {
            setTestCases([]);
        }
    }, [activeKey, pagination.current, pagination.pageSize, searchFilters, urlSuiteId, sortInfo, selectedMapType, environmentId, keyword]);

    // P-Fix-SuiteFullTextSearch: apply the full-text keyword server-side.
    // Resets to page 1 — otherwise a keyword with few hits while browsing a
    // later page yields an empty page (the same "查不到" symptom).
    const applyKeyword = useCallback((kw: string) => {
        const next = (kw || '').trim();
        setKeywordState(next);
        setPagination(prev => ({ ...prev, current: 1 }));
        updateUrlParams({ keyword: next, [ROUTE_PARAM_KEYS.page]: 1 });
    }, [updateUrlParams]);

    const handleSearch = useCallback((values: any) => {
        const formattedParams = {
            ...values,
            testDateStart: values.testDate?.[0]?.format('YYYY-MM-DD') || '',
            testDateEnd: values.testDate?.[1]?.format('YYYY-MM-DD') || '',
        };
        delete formattedParams.testDate;
        setSearchFilters(prev => ({ ...formattedParams, runResult: '', ...(prev.IsLockQuery && { IsLockQuery: true }) }));
        setPagination(prev => ({ ...prev, current: 1 }));
        updateUrlParams({
            ...formattedParams,
            [ROUTE_PARAM_KEYS.page]: 1,
            runResult: '',
        });
    }, [updateUrlParams]);

    const handleReset = useCallback(() => {
        persistLockedSearch(false);
        setSearchFilters({ ...DEFAULT_SEARCH_FILTERS });
        setPagination(prev => ({ ...prev, current: 1, total: prev.total }));
        updateUrlParams({
            testCaseId: '',
            testCaseName: '',
            module: '',
            priority: '',
            teststep: '',
            status: '',
            testDateStart: '',
            testDateEnd: '',
            runResult: '',
            libraryId: '',
            isAutomation: '',
            locked: '',
            [ROUTE_PARAM_KEYS.page]: 1,
        });
    }, [updateUrlParams]);

    const handleLockedSearch = useCallback((isLocked: boolean) => {
        persistLockedSearch(isLocked);
        setSearchFilters(prev => {
            const newFilters = { ...prev };
            if (isLocked) {
                newFilters.IsLockQuery = true;
            } else {
                delete newFilters.IsLockQuery;
            }
            return newFilters;
        });
        setPagination(prev => ({ ...prev, current: 1 }));
        updateUrlParams({
            locked: isLocked ? 'true' : '',
            [ROUTE_PARAM_KEYS.page]: 1,
        });
    }, [updateUrlParams]);

    const handlePageChange = useCallback((page: number, pageSize: number) => {
        setPagination(prev => ({ ...prev, current: page, pageSize }));
        updateUrlParams({
            [ROUTE_PARAM_KEYS.page]: page,
            [ROUTE_PARAM_KEYS.pageSize]: pageSize,
        });
    }, [updateUrlParams]);

    const handleTableChange = useCallback((_pagination: any, _filters: any, sorter: any) => {
        // Handle both single and multiple sorter cases (though only single is currently used)
        const s = Array.isArray(sorter) ? sorter[0] : sorter;
        
        if (s && s.field && s.order) {
            const newSortType = s.order === 'ascend' ? 'asc' : 'desc';
            setSortInfo({ sort: s.field, sortType: newSortType as 'asc' | 'desc' });
        } else {
            // Reset to default sort if sorting is cancelled or no sorter is present
            setSortInfo({ sort: 'Id', sortType: 'desc' });
        }
        setPagination(prev => ({ ...prev, current: 1 }));
        updateUrlParams({ [ROUTE_PARAM_KEYS.page]: 1 });
    }, [updateUrlParams]);

    const handleStatClick = useCallback((type: 'pass' | 'fail' | 'total' | 'running') => {
        if (type === 'running') {
            // Running filter: set status='2' (Running only), clear runResult
            setSearchFilters(prev => ({ ...prev, status: '2', runResult: '' }));
            setPagination(prev => ({ ...prev, current: 1 }));
            updateUrlParams({ status: '2', runResult: '', [ROUTE_PARAM_KEYS.page]: 1 });
            return;
        }
        // pass / fail / total: set runResult, clear status
        const runResultValue = type === 'pass' ? '1' : type === 'fail' ? '2' : '';
        setSearchFilters(prev => ({ ...prev, runResult: runResultValue, status: '' }));
        setPagination(prev => ({ ...prev, current: 1 }));
        updateUrlParams({ runResult: runResultValue, status: '', [ROUTE_PARAM_KEYS.page]: 1 });
    }, [updateUrlParams]);

    const updateTestCaseAutomationLocally = useCallback((testCaseId: string, isAutomation: number) => {
        setTestCases(prev => prev.map(tc => tc.Id === testCaseId ? { ...tc, IsAutomation: isAutomation } : tc));
    }, []);

    const updateTestCaseRunStatusLocally = useCallback((ids: string[]) => {
        const idSet = new Set(ids);
        const now = new Date().toISOString();
        setTestCases(prev => prev.map(tc =>
            idSet.has(tc.Id)
                ? { ...tc, RunStatus: '1', RunResult: '0', StartRunTime: now }
                : tc
        ));
    }, []);

    return {
        testCases,
        setTestCases,
        searchFilters,
        setSearchFilters,
        sortInfo,
        pagination,
        setPagination,
        searchLoading,
        fetchTestCases,
        refreshTestCaseList,
        getEffectiveSuiteId,
        handleSearch,
        handleReset,
        handleLockedSearch,
        handlePageChange,
        handleTableChange,
        handleStatClick,
        keyword,
        applyKeyword,
        updateTestCaseAutomationLocally,
        updateTestCaseRunStatusLocally,
    };
}
