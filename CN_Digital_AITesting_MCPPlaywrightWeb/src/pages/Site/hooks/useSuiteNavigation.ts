import { useState, useEffect, useMemo } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery } from 'react-query';
import dayjs from 'dayjs';
import { getSuiteList } from '@/api/projectApi';
import type { SuiteItem, StatsInfo, Associate, SearchFilters, PaginationState } from '../types';
import { getSelectedProject, DEFAULT_SEARCH_FILTERS } from '../types';
import {
    buildSuiteUrl,
    getProjectIdFromUrlOrStorage,
    mergeSearchParams,
    persistProjectId,
    ROUTE_PARAM_KEYS,
} from '@/utils/routeContext';

export function useSuiteNavigation() {
    const location = useLocation();
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const isDetailPage = location.pathname.includes('/Detail');

    const [urlSuiteId, setUrlSuiteId] = useState<string | null>(null);
    const [activeKey, setActiveKey] = useState<SuiteItem | string>('1');
    const [currentSuiteName, setCurrentSuiteName] = useState<string>('Test Suite');
    const [statsInfo, setStatsInfo] = useState<StatsInfo | null>(null);

    const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
    const routeProjectId = getProjectIdFromUrlOrStorage(searchParams) || getSelectedProject();
    const routeEnvironmentId = searchParams.get(ROUTE_PARAM_KEYS.environmentId) || sessionStorage.getItem('selectedEnvironmentId') || '';

    const suiteListFetcher = async () => {
        const projectId = routeProjectId;
        const envId = routeEnvironmentId;
        if (projectId) {
            persistProjectId(projectId);
        }
        try {
            const response = await getSuiteList({
                pageSize: 1000,
                pageIndex: 1,
                sort: 'Id',
                sortType: 'desc',
                totalCount: 0,
                projectId,
                name: '',
                summeryinfo: true,
                testCaseIds: '',
                environmentId: envId || '',
            });
            return response.data;
        } catch (error) {
            console.error('获取主题列表失败:', error);
            return { Data: [] };
        }
    };

    const { data: suiteData, refetch } = useQuery(['suiteList', routeProjectId, routeEnvironmentId], suiteListFetcher, { staleTime: 30000, refetchOnWindowFocus: false });
    const navList: SuiteItem[] = suiteData?.Data || [];

    const suiteOptions = useMemo(() => {
        return navList.map((item: Associate) => ({
            value: item.Id,
            label: item.Name,
        }));
    }, [navList]);

    // Restore page state from localStorage when returning from detail page
    const restorePageState = (
        setSearchFilters: (v: SearchFilters) => void,
        setPagination: (v: PaginationState | ((prev: PaginationState) => PaginationState)) => void,
        setSelectedMapType: (v: number | undefined) => void,
    ) => {
        const savedPageState = localStorage.getItem('sitePageState');
        if (savedPageState && !isDetailPage) {
            const hasUrlState = [
                ROUTE_PARAM_KEYS.page,
                ROUTE_PARAM_KEYS.pageSize,
                'testCaseId',
                'testCaseName',
                'module',
                'priority',
                'status',
                'isAutomation',
                'libraryId',
                'runResult',
            ].some((key) => searchParams.has(key));
            if (hasUrlState) {
                localStorage.removeItem('sitePageState');
                return;
            }

            try {
                const pageState = JSON.parse(savedPageState);
                if (pageState.searchFilters) {
                    setSearchFilters(pageState.searchFilters);
                    if (pageState.searchFilters.IsLockQuery) {
                        sessionStorage.setItem('lockedScriptCasesFilter', 'true');
                    } else {
                        sessionStorage.removeItem('lockedScriptCasesFilter');
                    }
                }
                if (pageState.pagination) setPagination(pageState.pagination);
                if (pageState.selectedMapType !== undefined) setSelectedMapType(pageState.selectedMapType);
                localStorage.removeItem('sitePageState');
            } catch (error) {
                console.error('恢复页面状态失败:', error);
            }
        }
    };

    // Sync URL suiteId & handle showCreateModal route state
    useEffect(() => {
        const suiteId = searchParams.get('suiteId');
        setUrlSuiteId(suiteId || null);

        const { state } = location;
        if (state && state.showCreateModal) {
            setIsCreateModalOpen(true);
            navigate(`${location.pathname}${location.search}`, { replace: true });
        }
    }, [searchParams, location, navigate]);

    // Auto-select suite when navList loads
    useEffect(() => {
        if (!navList || navList.length === 0) {
            return;
        }

        let targetSuite: SuiteItem | null = null;

        if (urlSuiteId) {
            targetSuite = navList.find((item: SuiteItem) => item.Id === urlSuiteId) || null;
        }

        if (!targetSuite) {
            const savedThemeId = localStorage.getItem('activeThemeId');
            if (savedThemeId) {
                targetSuite = navList.find((item: SuiteItem) => item.Id === savedThemeId) || null;
            }
        }

        if (!targetSuite && navList.length > 0) {
            targetSuite = navList[0];
        }

        if (targetSuite) {
            const currentId = typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : '';
            if (currentId !== targetSuite.Id) {
                setActiveKey(targetSuite);
                setCurrentSuiteName(targetSuite.Name || 'Test Suite');
                setStatsInfo({
                    Id: targetSuite.Id || '',
                    Count: targetSuite.Count || 0,
                    Pass: targetSuite.Pass || 0,
                    Fail: targetSuite.Fail || 0,
                    Pending: targetSuite.Pending || 0,
                    Running: targetSuite.Running || 0,
                    NoStartCount: targetSuite.NoStartCount || 0,
                    NoRunCount: targetSuite.NoRunCount || 0,
                    CancelledCount: targetSuite.CancelledCount || 0,
                    BaseModifyTime: targetSuite.RunTime || dayjs().format('MM-DD HH:mm:ss'),
                    Description: targetSuite.Description || '',
                    RunTime: targetSuite.RunTime || dayjs().format('YYYY-MM-DD'),
                });
                if (!urlSuiteId || urlSuiteId !== targetSuite.Id) {
                    const nextParams = mergeSearchParams(location.search, {
                        [ROUTE_PARAM_KEYS.projectId]: routeProjectId || targetSuite.ProjectId,
                        [ROUTE_PARAM_KEYS.suiteId]: targetSuite.Id,
                        [ROUTE_PARAM_KEYS.environmentId]: routeEnvironmentId,
                    });
                    navigate(`${location.pathname}?${nextParams.toString()}`, { replace: true });
                }
            }
        }
    }, [navList, urlSuiteId, navigate, location.pathname, location.search, searchParams]);

    const handleNavClick = (
        item: SuiteItem,
        setSelectedRowKeys: (keys: any[]) => void,
        setSearchFilters: (v: SearchFilters) => void,
        setPagination: (v: PaginationState | ((prev: PaginationState) => PaginationState)) => void,
    ) => {
        const currentKey = typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : '';
        const currentId = localStorage.getItem('activeThemeId');
        if ((currentKey === '' && currentId === item.Id) || currentKey === item.Id) {
            return;
        }

        localStorage.removeItem('sitePageState');
        setActiveKey(item);
        localStorage.setItem('activeThemeId', item.Id);
        setUrlSuiteId(item.Id);
        navigate(buildSuiteUrl({
            projectId: routeProjectId || item.ProjectId,
            suiteId: item.Id,
            environmentId: routeEnvironmentId,
        }), { replace: true });

        setStatsInfo({
            Id: item.Id,
            Count: item.Count,
            Pass: item.Pass,
            Fail: item.Fail,
            Pending: item.Pending,
            Running: item.Running || 0,
            NoStartCount: item.NoStartCount || 0,
            NoRunCount: item.NoRunCount || 0,
            CancelledCount: item.CancelledCount || 0,
            BaseModifyTime: item.RunTime || dayjs().format('MM-DD HH:mm:ss'),
            Description: item.Description,
            RunTime: item.RunTime || dayjs().format('YYYY-MM-DD'),
        });
        setCurrentSuiteName(item.Name || 'Test Centific Website');
        setSelectedRowKeys([]);
        const isLocked = sessionStorage.getItem('lockedScriptCasesFilter') === 'true';
        setSearchFilters({ ...DEFAULT_SEARCH_FILTERS, ...(isLocked && { IsLockQuery: true }) });
        setPagination((prev: PaginationState) => ({ ...prev, current: 1, total: item.Count ?? 1 }));
    };

    return {
        urlSuiteId,
        activeKey,
        setActiveKey,
        currentSuiteName,
        statsInfo,
        navList,
        suiteOptions,
        isDetailPage,
        navigate,
        searchParams,
        isCreateModalOpen,
        setIsCreateModalOpen,
        refetch,
        handleNavClick,
        restorePageState,
    };
}
