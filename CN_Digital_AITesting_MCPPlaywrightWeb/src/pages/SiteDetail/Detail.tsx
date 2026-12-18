import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Layout } from 'antd';
import TestCasePage from './commponents/testCasePage/testCasePage';
import DebugInfoDrawer from '@/components/DebugInfoDrawer';
import { useDebugInfo } from '@/hooks/useDebugInfo';

import './index.less';
import { getTestcaseDetail, getTestCaseRunResult, getSuiteList, getProjectList } from '@/api/projectApi';
import type { GhostHint } from '@/api/projectApi';
import type { suiteDetail, TestResult } from '@/types/suite';
import { useQuery } from 'react-query';
import { resolveSelectedEnvironment } from '@/utils/environment';
import {
  getProjectIdFromUrlOrStorage,
  mergeSearchParams,
  persistProjectId,
  ROUTE_PARAM_KEYS,
} from '@/utils/routeContext';
const { Content } = Layout;


// 路由参数接口
interface RouteParams {
  id: string;
  [key: string]: string | undefined; // 添加索引签名
}

interface DataItem {
  Id: number | string; // id 可能是数字或字符串
  Name: string;
  // 如果还有其他属性，也可以在这里添加
}

/** 无运行记录 / 接口未返回 Data 时的占位，避免 Started 误为 true 导致 Run 按钮整页锁定 */
const IDLE_RUN_DETAIL: TestResult = {
  Started: false,
  Steps: [],
};

const Detail: React.FC = ({ }) => {
  const [testDetail, setTestDetail] = useState<suiteDetail>({ TestName: '', Id: '' });
  const [runDetail, setRunDetail] = useState<TestResult>(IDLE_RUN_DETAIL);
  const [error, setError] = useState<string | null>(null);
  // Ghost hint is lifted from TestCasePage -> Detail so DebugInfoDrawer's L4 tab can access it.
  // Without lifting, the hint data would be trapped inside TestCasePage.
  const [ghostHint, setGhostHint] = useState<GhostHint | null>(null);
  // const [isLoading, setIsLoading] = useState<boolean>(false);

  const { id } = useParams<RouteParams>();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const urlSuiteId = searchParams.get('suiteId');
  const urlEnvironmentId = searchParams.get(ROUTE_PARAM_KEYS.environmentId);
  const [environmentId, setEnvironmentId] = useState<string>('');

  const effectiveSuiteId = urlSuiteId || '';
  const debugInfo = useDebugInfo(effectiveSuiteId, id);

  const getSelectedProject = useCallback(() => {
    return getProjectIdFromUrlOrStorage(searchParams) || 0;
  }, [searchParams]);

  const syncContextToUrl = useCallback((values: { projectId?: string | number; environmentId?: string; suiteId?: string }) => {
    const nextParams = mergeSearchParams(location.search, {
      [ROUTE_PARAM_KEYS.projectId]: values.projectId,
      [ROUTE_PARAM_KEYS.environmentId]: values.environmentId,
      [ROUTE_PARAM_KEYS.suiteId]: values.suiteId ?? effectiveSuiteId,
    });
    const nextSearch = nextParams.toString();
    if (nextSearch !== searchParams.toString()) {
      navigate(`${location.pathname}?${nextSearch}`, { replace: true });
    }
  }, [effectiveSuiteId, location.pathname, location.search, navigate, searchParams]);

  const fetchAndSetEnvironmentId = useCallback(async (overrideProjectId?: string) => {
    let projectId = overrideProjectId || getSelectedProject();

    if (!projectId || projectId === 0) {
      try {
        const projectResponse = await getProjectList();
        const projectList = projectResponse?.data?.Data || [];
        if (projectList.length > 0) {
          const firstProject = projectList[0];
          projectId = firstProject.Id;
          persistProjectId(projectId);
          if (firstProject.Name) {
            localStorage.setItem('selectedProjectName', firstProject.Name);
          }
        } else {
          setEnvironmentId('');
          return;
        }
      } catch (projectError) {
        setEnvironmentId('');
        return;
      }
    }

    try {
      persistProjectId(projectId);
      const selectedEnv = await resolveSelectedEnvironment(projectId, urlEnvironmentId);
      if (!selectedEnv) {
        setEnvironmentId('');
        return;
      }

      setEnvironmentId(selectedEnv.id);
      syncContextToUrl({ projectId, environmentId: selectedEnv.id });
    } catch (envError) {
      setEnvironmentId('');
    }
  }, [getSelectedProject, syncContextToUrl, urlEnvironmentId]);

  const fetchDetail = useCallback(async (TestCaseId: string) => {
    setError(null);

    let latestRunStatus: number | undefined;
    const suiteIdParam = effectiveSuiteId || undefined;
    const envId = environmentId || undefined;

    try {
      const res = await getTestcaseDetail({ TestCaseId, environmentId: envId, suiteId: suiteIdParam });
      if (res.data?.Data) {
        latestRunStatus = res.data.Data.RunStatus;
        setTestDetail(res.data.Data);

        if (res.data.Data.ProjectId) {
          syncContextToUrl({ projectId: res.data.Data.ProjectId, environmentId, suiteId: effectiveSuiteId || res.data.Data.SuiteId });
        }

        if (!environmentId && res.data.Data.ProjectId) {
          await fetchAndSetEnvironmentId(res.data.Data.ProjectId);
        }
      } else {
        setTestDetail({ TestName: '', Id: '' });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '未知错误');
      return;
    }

    if (!environmentId) {
      return;
    }

    try {
      const runRes = await getTestCaseRunResult({ TestCaseId, environmentId: envId, suiteId: suiteIdParam });
      if (runRes.data?.Data) {
        const runData = runRes.data.Data;
        if (latestRunStatus === 0 && runData.Started) {
          runData.Started = false;
        }
        setRunDetail(runData);
      } else if (latestRunStatus === 1 || latestRunStatus === 2 || latestRunStatus === 4) {
        setRunDetail({ ...IDLE_RUN_DETAIL, Finished: false, Started: latestRunStatus === 2 });
      } else {
        setRunDetail(IDLE_RUN_DETAIL);
      }
    } catch {
      if (latestRunStatus === 1 || latestRunStatus === 2 || latestRunStatus === 4) {
        setRunDetail({ ...IDLE_RUN_DETAIL, Finished: false, Started: latestRunStatus === 2 });
      } else {
        setRunDetail(IDLE_RUN_DETAIL);
      }
    }
  }, [environmentId, effectiveSuiteId, fetchAndSetEnvironmentId, syncContextToUrl]);

  const refreshPage = useCallback(() => {
    if (!id) return;
    void fetchDetail(id);
  }, [id, fetchDetail]);

  useEffect(() => {
    fetchAndSetEnvironmentId();
  }, [fetchAndSetEnvironmentId]);


  // suiteList接口
  const suiteList = async () => {
    if (!testDetail.ProjectId) return { Data: [] }; // 防止无ProjectId时调用

    const envId = environmentId;


    const { data } = await getSuiteList({
      pageSize: 100,
      pageIndex: 1,
      sort: "id",
      sortType: "desc",
      totalCount: 0,
      projectId: testDetail.ProjectId,
      name: "",
      environmentId: envId || ''
    });
    return data;
  };

  const { data: suiteData } = useQuery(
    ['suiteList', testDetail.ProjectId], // 添加 ProjectId 作为查询key的一部分
    suiteList,
    { enabled: !!testDetail.ProjectId } // 只在有ProjectId时启用查询
  );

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


  // P-Fix-AutoLoadRunResult: auto-load last run result on page open.
  // Before this fix, the user had to manually refresh to see the last run result.
  // Root cause: on initial mount, environmentId='' (async-fetched later), so the first
  // fetchDetail() call hit `if (!environmentId) return;` at L144 and skipped the
  // getTestCaseRunResult API call. When environmentId was set later, the useEffect
  // didn't re-trigger because environmentId wasn't in its dep list.
  // Fix: add environmentId to deps so fetchDetail re-runs after envId is resolved.
  // Reset runDetail only when id changes (case switch), not when environmentId resolves,
  // to avoid flicker of stale data during envId fetch.
  const prevIdRef = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!id) return;
    if (prevIdRef.current !== id) {
      setRunDetail(IDLE_RUN_DETAIL);
      prevIdRef.current = id;
    }
    if (!environmentId) return; // wait for environmentId to be resolved
    void fetchDetail(id);
  }, [id, environmentId, fetchDetail]);


  return (
    <div className="site-detail-root">
      <Content>
        <div className="detail-page">
          {error ? (
            <div className="error-message">{error}</div>
          ) : (
            <TestCasePage
              key={`${id}-${environmentId}-${effectiveSuiteId || 'nosuite'}`}
              detail={testDetail}
              runDetail={runDetail}
              suiteOptions={suiteOptions}
              refreshPage={refreshPage}
              routeTestCaseId={id}
              currentSuiteId={effectiveSuiteId}
              currentEnvironmentId={environmentId}
              onOpenDebugInfo={debugInfo.openDrawer}
              debugInfoUnreadCount={debugInfo.unreadCount}
              onGhostHintChange={setGhostHint}
            ></TestCasePage>
          )}
        </div>
        <DebugInfoDrawer
          open={debugInfo.isDrawerOpen}
          onClose={debugInfo.closeDrawer}
          entries={debugInfo.filteredEntries}
          totalCount={debugInfo.debugInfoEntries.length}
          unreadCount={debugInfo.unreadCount}
          isLoading={debugInfo.isLoading}
          debugInfoLevel={debugInfo.debugInfoLevel}
          minSeverity={debugInfo.minSeverity}
          onSeverityChange={debugInfo.setMinSeverity}
          debugInfoError={debugInfo.debugInfoError}
          onClearError={debugInfo.clearError}
          onMarkAsRead={() => {
            const ids = debugInfo.debugInfoEntries
              .filter((e) => !(e as any)._isRead)
              .map((e) => e.Id);
            if (ids.length > 0) debugInfo.handleMarkAsRead(ids);
          }}
          onClearAll={debugInfo.handleClearAll}
          isFilteredByTestCase={debugInfo.isFilteredByTestCase}
          onToggleTestCaseFilter={debugInfo.toggleTestCaseFilter}
          hasTestCaseId={!!id}
          ghostHint={ghostHint}
          onDismissGhost={() => setGhostHint(null)}
        />
      </Content>
    </div>
  );
};

export default Detail;