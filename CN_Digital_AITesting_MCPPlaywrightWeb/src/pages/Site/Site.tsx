import React, { useMemo, useEffect, useState, useCallback } from 'react';
import { createOrUpdateSuite, getSuite } from '../../api/suite';
import { getVariableDependencyGraph } from '@/api/projectApi';
import { Flex, Table, Button, Empty, Switch, Badge, Space, Divider, Tooltip, Input, message, Drawer } from 'antd';
import { Outlet } from 'react-router-dom';
import { CustomPagination } from '../../components/CustomPagination/CustomPagination';
import { createStyles } from 'antd-style';

import ThemeTest from './components/themeTest/themeTest';
import TopHead from './components/topHead/topHead';
import StatisticsInfo from '../Library/components/StatisticsInfo';
import RunningQueueAccordion from './components/RunningQueueAccordion';
import BottomDetailDrawer from './components/BottomDetailDrawer';
import TagNameEditor from './components/TagNameEditor';
import ModalGroup from './components/ModalGroup';
import DynamicExecutionPlanDrawer from './components/DynamicExecutionPlanDrawer';
import ExecutionTracePanel from '../SiteDetail/commponents/testCasePage/ExecutionTracePanel';
import ElementAliasListPage from '../SiteDetail/commponents/ElementAliasListPage';
import GlobalVariableModal from './components/GlobalVariableModal';
import AiSuggestionModal from './components/AiSuggestionModal';
import PrecheckRerunModal from './components/PrecheckRerunModal';
import DebugInfoDrawer from '@/components/DebugInfoDrawer';
import DriftRecoveryCard, { type DriftRecoveryCounts } from '@/components/DriftRecoveryCard';
import UiDriftReasons from '@/components/UiDriftReasons';
import { useDebugInfo } from '@/hooks/useDebugInfo';

import { useSuiteNavigation } from './hooks/useSuiteNavigation';
import { useBatchStandardizeJob } from './hooks/useBatchStandardizeJob';
import BatchStandardizeDrawer from './components/BatchStandardizeDrawer';
import { useTestCaseList } from './hooks/useTestCaseList';
import { useTestCaseActions } from './hooks/useTestCaseActions';
import { useRunningQueue } from './hooks/useRunningQueue';
import { useModals } from './hooks/useModals';
import { useEnvironment } from './hooks/useEnvironment';
import { getTestCaseColumns, getRunningQueueColumns } from './columns';
import { buildCaseDetailUrl, getProjectIdFromUrlOrStorage } from '@/utils/routeContext';
import { getVerdictAnnotations } from '@/api/harnessService';
import type { VerdictAnnotationsResponse } from '@/api/harnessService';
import { summarizeVerdictAnnotations } from '@/utils/verdictDisplay';

import type { TestCase, SuiteItem, FieldConfig, VariableDependencyGraph } from './types';
import { getSelectedProject } from './types';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';

import { EditOutlined, DeleteOutlined, PlayCircleOutlined, FileExcelOutlined, PlusCircleOutlined, AppstoreOutlined, BugOutlined, ApartmentOutlined, GlobalOutlined, BlockOutlined, ReloadOutlined, ToolOutlined, ThunderboltOutlined, UnorderedListOutlined } from '@ant-design/icons';
import { parseStandardizePerCaseResults } from './hooks/useBatchStandardizeJob';

// import bookmark from '../../assets/icon/bookmark-plus.png';

import './index.less';

const useStyle = createStyles(({ prefixCls, css }) => ({
    customTable: css`
    && {
      .${prefixCls}-table-container {
        padding-bottom: 10px;
        overflow: auto;
        scrollbar-width: thin;
        scrollbar-color: #eaeaea transparent;
        &::-webkit-scrollbar { width: 8px; height: 8px; }
        &::-webkit-scrollbar-track { background: transparent; }
        &::-webkit-scrollbar-thumb {
          background-color: #eaeaea; border-radius: 4px;
          &:hover { background-color: #c1c1c1; }
        }
      }

      .${prefixCls}-table-body {
        &::-webkit-scrollbar { width: 8px; height: 8px; }
        &::-webkit-scrollbar-thumb { background: #c1c1c1; border-radius: 4px; &:hover { background-color: #a0a0a0; } }
        &::-webkit-scrollbar-track { background: #f1f1f1; border-radius: 4px; }
        &::-webkit-scrollbar-corner { background: #f1f1f1; }
      }

      /* 统一表头风格：浅灰底 + 深字（与 antd 默认协调） */
      .${prefixCls}-table-thead > tr > th {
        background: #ebebeb !important;
        color: #1f1f1f !important;
        font-weight: 600;
        font-size: 13px;
        padding: 12px 16px;
        border-bottom: 1px solid #d9d9d9;
        &:hover {
          background: #dcdcdc !important;
        }
      }

      /* 关键修复：右侧固定(Operation)列层级不足时，会被其它列 hover/溢出内容盖住
         注意：这里只处理 tbody 的 td，避免误伤表头颜色 */
      .${prefixCls}-table-tbody > tr > td.${prefixCls}-table-cell-fix-right,
      .${prefixCls}-table-tbody > tr > td.${prefixCls}-table-cell-fix-right-first,
      .${prefixCls}-table-tbody > tr > td.${prefixCls}-table-cell-fix-right-last,
      .${prefixCls}-table-tbody > tr > td.${prefixCls}-table-cell-fix-left,
      .${prefixCls}-table-tbody > tr > td.${prefixCls}-table-cell-fix-left-first,
      .${prefixCls}-table-tbody > tr > td.${prefixCls}-table-cell-fix-left-last {
        z-index: 200;
        background: #fff !important;
        background-color: #fff !important;
        background-clip: padding-box;
      }

      .${prefixCls}-table-thead > tr > th.${prefixCls}-table-cell-fix-right,
      .${prefixCls}-table-thead > tr > th.${prefixCls}-table-cell-fix-right-first,
      .${prefixCls}-table-thead > tr > th.${prefixCls}-table-cell-fix-right-last,
      .${prefixCls}-table-thead > tr > th.${prefixCls}-table-cell-fix-left,
      .${prefixCls}-table-thead > tr > th.${prefixCls}-table-cell-fix-left-first,
      .${prefixCls}-table-thead > tr > th.${prefixCls}-table-cell-fix-left-last {
        z-index: 210;
        background: #ebebeb !important;
        color: #1f1f1f !important;
      }

      /* hover / selected 时也要保持 fixed 列不透明白底，否则会"透出"左侧列文字 */
      .${prefixCls}-table-tbody > tr:hover > td.${prefixCls}-table-cell-fix-right,
      .${prefixCls}-table-tbody > tr:hover > td.${prefixCls}-table-cell-fix-right-first,
      .${prefixCls}-table-tbody > tr:hover > td.${prefixCls}-table-cell-fix-right-last,
      .${prefixCls}-table-tbody > tr:hover > td.${prefixCls}-table-cell-fix-left,
      .${prefixCls}-table-tbody > tr:hover > td.${prefixCls}-table-cell-fix-left-first,
      .${prefixCls}-table-tbody > tr:hover > td.${prefixCls}-table-cell-fix-left-last,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-right,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-right-first,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-right-last,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-left,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-left-first,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-left-last {
        background: #fff !important;
        background-color: #fff !important;
      }

      /* 根因修复：禁止非固定列内容在 hover/高亮时溢出到右侧固定列区域 */
      .${prefixCls}-table-tbody > tr > td:not(.${prefixCls}-table-cell-fix-right):not(.${prefixCls}-table-cell-fix-right-first):not(.${prefixCls}-table-cell-fix-right-last):not(.${prefixCls}-table-cell-fix-left):not(.${prefixCls}-table-cell-fix-left-first):not(.${prefixCls}-table-cell-fix-left-last) {
        overflow: hidden;
      }

      /* 兜底：所有单元格建立局部层叠上下文，避免 hover 时意外提升覆盖层级 */
      .${prefixCls}-table-cell {
        position: relative;
        z-index: 1;
      }

      /* 选中行与过渡动画：更柔和、更清晰 */
      .${prefixCls}-table-tbody > tr > td {
        transition: background-color 160ms ease, box-shadow 160ms ease;
      }

      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td {
        background: rgba(0, 96, 218, 0.10) !important;
      }

      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td {
        background: rgba(0, 96, 218, 0.14) !important;
      }

      /* 选中行背景会覆盖 fixed 列白底（都是 !important），这里在末尾再压一遍，确保不会"透字到操作栏" */
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-right,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-right-first,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-right-last,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-left,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-left-first,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td.${prefixCls}-table-cell-fix-left-last,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td.${prefixCls}-table-cell-fix-right,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td.${prefixCls}-table-cell-fix-right-first,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td.${prefixCls}-table-cell-fix-right-last,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td.${prefixCls}-table-cell-fix-left,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td.${prefixCls}-table-cell-fix-left-first,
      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td.${prefixCls}-table-cell-fix-left-last {
        background: #fff !important;
        background-color: #fff !important;
      }
    }
  `,
    blueLink: css`color: #1890ff; text-decoration: underline; cursor: pointer; margin-left: 10px;`,
    fixedRowHeight: css`.ant-table-tbody > tr > td { height: 40px; padding: 8px 16px; }`,
    truncatedContent: css`
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
    overflow: hidden; text-overflow: ellipsis; max-height: 40px; line-height: 1.2;
  `,
    richTextContent: css`max-width: 650px; max-height: 400px; overflow: auto; p { margin: 4px 0; } ul, ol { padding-left: 20px; margin: 4px 0; } li { margin: 2px 0; }`,
    darkModal: css`:global(.ai-testing-modal-content) { max-width: 500px !important; background-color: #333 !important; color: #fff !important; :global(.ant-tooltip-inner) { max-width: 500px !important; white-space: normal; word-wrap: break-word; } }`,
    /* 高于表格 fixed Operation 列（customTable 内 tbody 200 / thead 210），避免 Running Queue 被遮挡 */
    accordionContainer: css`
    position: fixed; bottom: 0px; right: 0px; z-index: 500;
    transition: all 0.3s ease; box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
    border-radius: 8px; overflow: hidden; display: flex; flex-direction: column;
    background-color: rgba(255, 255, 255, 0.95); border: 1px solid #e8e8e8;
    box-sizing: border-box; min-width: 0;
  `,
    accordionHeader: css`padding: 12px 16px; background: #ffffff; border-radius: 0; display: flex; justify-content: space-between; align-items: center; cursor: pointer; z-index: 2; font-size: 16px; font-weight: 600;`,
    accordionContent: css`overflow: auto; transition: max-height 0.3s ease; background: white; flex: 1; min-height: 0; display: flex; flex-direction: column;`,
    accordionTitle: css`display: flex; justify-content: space-between; align-items: center; width: 100%; .count { padding-left: 30px; color: #52c41a; font-weight: bold; }`,
    /* 与上方 customTable 选中行一致（Running Queue 内表格单独 class，需重复选中样式） */
    runningQueueTable: css`
    && {
      height: 100%;
      flex: 1;

      .${prefixCls}-table-container {
        height: 100%;

        .${prefixCls}-table-body {
          max-height: none !important;
        }
      }

      .${prefixCls}-table-tbody > tr > td {
        transition: background-color 160ms ease, box-shadow 160ms ease;
      }

      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected > td {
        background: rgba(0, 96, 218, 0.10) !important;
      }

      .${prefixCls}-table-tbody > tr.${prefixCls}-table-row-selected:hover > td {
        background: rgba(0, 96, 218, 0.14) !important;
      }
    }
  `,
    threeLineHeight: css`display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; white-space: pre-wrap;`,
    bottomDrawer: css`
    position: fixed; bottom: 0; left: 0; right: 0; z-index: 19999; background: white;
    box-shadow: 0 -4px 12px rgba(0, 0, 0, 0.15); border-radius: 12px 12px 0 0;
    transition: transform 0.3s ease-out; transform: translateY(100%);
    width: 65%; margin: 0 auto; min-height: 200px; max-height: 380px; box-sizing: border-box;
    overflow: hidden;
    display: flex; flex-direction: column;
    &.open { transform: translateY(0); }
  `,
    bottomDrawerHeader: css`
    display: flex; justify-content: space-between; align-items: center; gap: 16px;
    flex-shrink: 0;
    padding: 16px 24px; background: #ffffff; border-bottom: 1px solid #e8e8e8;
    font-size: 18px; font-weight: 600;
    h3 { margin: 0; flex: 1; min-width: 0; font-size: inherit; font-weight: inherit; line-height: 1.3; }
  `,
    bottomDrawerCloseBtn: css`flex-shrink: 0; cursor: pointer; color: #999; font-size: 20px; transition: color 0.2s; &:hover { color: #333; }`,
    tableWrapper: css`display: flex; flex-direction: column; flex: 1; min-height: 0;`,
    tableContainer: css`
        display: flex;
        flex-direction: column;
        flex: 1;
        min-height: 0;
        overflow: hidden;
        background: #fff;

        .${prefixCls}-table-wrapper {
          flex: 1;
          min-height: 0;
          overflow: hidden; /* fixed 列依赖该裁切/层叠上下文，避免内容溢出盖住操作栏 */
          display: flex;
          flex-direction: column;
        }

        .${prefixCls}-table {
          flex: 1;
          min-height: 0;
          display: flex;
          flex-direction: column;
          overflow: hidden; /* 避免非固定列内容溢出到右侧 fixed(Operation) 列 */
        }

        .${prefixCls}-table-container {
            flex: 1;
            min-height: 0;
            overflow: auto;
            padding-bottom: 10px;
            scrollbar-width: thin; scrollbar-color: #eaeaea transparent;
            &::-webkit-scrollbar { width: 8px; height: 8px; }
            &::-webkit-scrollbar-track { background: transparent; }
            &::-webkit-scrollbar-thumb { background-color: #eaeaea; border-radius: 4px; &:hover { background-color: #c1c1c1; } }
        }
    `,
    paginationBar: css`
      flex-shrink: 0;
      width: 100%;
      background: #fff;
    `,
    bottomDrawerContent: css`
    flex: 1; min-height: 0; overflow-y: auto; padding: 24px; background: white; font-size: 20px;
    white-space: pre-wrap; word-wrap: break-word; line-height: 2;
    p { margin: 12px 0; line-height: 2.6; }
    ul, ol { padding-left: 24px; margin: 12px 0; li { margin: 8px 0; } }
    pre { background: #f5f5f5; padding: 12px; border-radius: 4px; overflow: auto; margin: 12px 0; }
    code { font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace; background: #f5f5f5; padding: 2px 6px; border-radius: 4px; font-size: 14px; }
  `,
}));

const Site: React.FC = () => {
    const { styles } = useStyle();

    // --- Hooks ---
    const env = useEnvironment();
    const suiteNav = useSuiteNavigation();

    const [selectedMapType, setSelectedMapType] = React.useState<number | undefined>(undefined);
    const [isDynamicExecutionPlanOpen, setIsDynamicExecutionPlanOpen] = useState(false);
    const [isGlobalVariableOpen, setIsGlobalVariableOpen] = useState(false);
    const [isSkipCasesChecked, setIsSkipCasesChecked] = useState(false);
    const [isRunFromStartChecked, setIsRunFromStartChecked] = useState(false);
    // Batch Standardize job state (suite-level bulk re-standardize).
    // P-Fix-BatchStandardize-StatusUI (2026-09-10): job state + incremental
    // log accumulation moved into useBatchStandardizeJob so the toolbar badge
    // and the status Drawer share one instance.
    const batchStandardize = useBatchStandardizeJob({
        onFinished: (st) => {
            if (st === 'success') suiteNav.refetch();
        },
    });
    const [isBatchStdStatusOpen, setIsBatchStdStatusOpen] = useState(false);
    const handleBatchStandardize = () => {
        // P-Fix-SuiteContextId (2026-09-09): resolve the suite from the page's
        // ACTUAL selection (activeKey, set by auto-select/handleNavClick) with
        // the URL param as fallback. Reading urlSuiteId alone false-errored
        // "Please select a suite first" whenever the suite was auto-selected
        // without a suiteId in the URL — user is already inside the suite.
        const suiteId = (typeof suiteNav.activeKey === 'object' && suiteNav.activeKey?.Id)
            ? suiteNav.activeKey.Id
            : (suiteNav.urlSuiteId || '');
        if (!suiteId) {
            message.error('Please select a suite first');
            return;
        }
        // P-Fix-BatchStandardize-Scope (2026-09-10): standardize ONLY the
        // checked rows — same semantics as Batch Run. Previously this
        // standardized the WHOLE suite (170 cases × 8 steps of LLM calls =
        // the 429 storm, plus refreshed hints on cases nobody asked to touch).
        const caseIds = testCaseActions.selectedRowKeys.map(String);
        if (caseIds.length === 0) {
            message.error('Please select test cases to standardize');
            return;
        }
        batchStandardize.start(suiteId, caseIds);
    };
    // UI Drift Recovery — collapsed into a toolbar button + badge
    // (P-Fix-BatchStandardize-StatusUI). The card itself (full feature set)
    // lives inside the Drawer; DriftRecoveryCard reports its counts up via
    // onCountsChange so the button badge stays live.
    const [isDriftDrawerOpen, setIsDriftDrawerOpen] = useState(false);
    const [driftCounts, setDriftCounts] = useState<DriftRecoveryCounts>({
        driftedCount: null,
        smokePendingCount: null,
        status: '',
    });
    // Toolbar badge for the Batch Standardize status chip: blue = running
    // (count = case total once the job's dispatch line arrives), red =
    // failed + not-updated, green = all persisted OK. Derived from the job's
    // own log lines — no backend change.
    const stdBadge = (() => {
        const b = batchStandardize;
        if (b.status === 'running') return { count: b.caseCount, color: '#1677ff' };
        if (b.status === '') return null;
        const perCase = parseStandardizePerCaseResults(b.logs);
        const failedCount = [...perCase.values()].filter((v) => v === 'failed').length;
        const failures = failedCount + Math.max(0, (b.caseCount || perCase.size) - perCase.size);
        if (failures > 0) return { count: failures, color: '#ff4d4f' };
        return { count: perCase.size, color: '#52c41a' };
    })();
    const [isLoginMutexChecked, setIsLoginMutexChecked] = useState(false);
    const [hasActiveRuns, setHasActiveRuns] = useState(false);
    const [aliasListVisible, setAliasListVisible] = useState(false);
    const [tracePanelVisible, setTracePanelVisible] = useState(false);
    const [caseSearchKeyword, setCaseSearchKeyword] = useState('');
    const [aiSuggestionRecord, setAiSuggestionRecord] = useState<TestCase | null>(null);
    const [dependencyGraph, setDependencyGraph] = useState<VariableDependencyGraph | null>(null);
    const [highlightedCaseIds, setHighlightedCaseIds] = useState<Set<string>>(new Set());
    const [clickedCaseId, setClickedCaseId] = useState<string | null>(null);
    const [executionPlanExpandedIds, setExecutionPlanExpandedIds] = useState<Set<string>>(new Set());
    const [isPrecheckRerunOpen, setIsPrecheckRerunOpen] = useState(false);

    const debugInfo = useDebugInfo(suiteNav.urlSuiteId);

    useEffect(() => {
        const suiteId = suiteNav.urlSuiteId;
        if (suiteId) {
            getSuite(suiteId)
                .then((suite) => {
                    setIsSkipCasesChecked(suite.DebugMode === 1);
                    setIsLoginMutexChecked(suite.EnableLoginMutex === true);
                })
                .catch((error) => {
                    console.error('Error fetching suite:', error);
                });
        }
    }, [suiteNav.urlSuiteId]);

    useEffect(() => {
        testCaseActions.resetBatchRunId();
    }, [suiteNav.urlSuiteId]);

    useEffect(() => {
        const suiteId = suiteNav.urlSuiteId;
        if (suiteId) {
            getVariableDependencyGraph(suiteId)
                .then((res) => {
                    setDependencyGraph(res.data?.Data || null);
                })
                .catch(() => {
                    setDependencyGraph(null);
                });
        } else {
            setDependencyGraph(null);
        }
    }, [suiteNav.urlSuiteId]);

    const testCaseList = useTestCaseList({
        activeKey: suiteNav.activeKey,
        urlSuiteId: suiteNav.urlSuiteId,
        environmentId: env.environmentId,
        selectedMapType,
    });

    const runningQueue = useRunningQueue({
        activeKey: suiteNav.activeKey,
        environmentId: env.environmentId,
    });

    useEffect(() => {
        const activeCases = testCaseList.testCases?.some(tc => tc.RunStatus === '1' || tc.RunStatus === '2');
        setHasActiveRuns(!!activeCases);
    }, [testCaseList.testCases]);

    useEffect(() => {
        if (!hasActiveRuns) return;
        const interval = setInterval(() => {
            testCaseList.refreshTestCaseList();
        }, 5000);
        return () => clearInterval(interval);
    }, [hasActiveRuns]);

    const modals = useModals({
        activeKey: suiteNav.activeKey,
        setActiveKey: suiteNav.setActiveKey,
        setTestCases: testCaseList.setTestCases,
        environmentId: env.environmentId,
        refetchSuiteList: suiteNav.refetch,
        handleSearch: testCaseList.handleSearch,
    });

    const testCaseActions = useTestCaseActions({
        activeKey: suiteNav.activeKey,
        urlSuiteId: suiteNav.urlSuiteId,
        environmentId: env.environmentId,
        testCases: testCaseList.testCases,
        pagination: testCaseList.pagination,
        searchFilters: testCaseList.searchFilters,
        selectedMapType,
        currentSuiteName: suiteNav.currentSuiteName,
        fetchTestCases: testCaseList.fetchTestCases,
        refreshTestCaseList: testCaseList.refreshTestCaseList,
        refetchSuiteList: suiteNav.refetch,
        setIsAccordionExpanded: runningQueue.setIsAccordionExpanded,
        refetchQueueData: runningQueue.refetchQueueData,
        updateTestCaseAutomationLocally: testCaseList.updateTestCaseAutomationLocally,
        updateTestCaseRunStatusLocally: testCaseList.updateTestCaseRunStatusLocally,
        runFromStart: isRunFromStartChecked,
    });

    // Restore page state on mount
    useEffect(() => {
        suiteNav.restorePageState(
            testCaseList.setSearchFilters,
            testCaseList.setPagination,
            setSelectedMapType,
        );
    }, [suiteNav.isDetailPage]);

    // Task 1 (P1, spec add-journey-e2e-cases-project-overview-verdict-taxonomy):
    // fetch per-case verdict annotations (wall_held / environment_blocked /
    // vacuous) from the MCP read-only endpoint. Read-only; fetch failure or
    // missing report → null → UI shows no tags + "无注记" card state.
    const [verdictAnnotations, setVerdictAnnotations] = useState<VerdictAnnotationsResponse | null>(null);
    useEffect(() => {
        const projectId = getProjectIdFromUrlOrStorage(window.location.search);
        if (!projectId) return;
        let alive = true;
        getVerdictAnnotations({ projectId })
            .then((res) => { if (alive) setVerdictAnnotations(res); })
            .catch(() => { if (alive) setVerdictAnnotations(null); });
        return () => { alive = false; };
    }, []);
    const verdictMap = useMemo(() => verdictAnnotations?.verdicts ?? {}, [verdictAnnotations]);
    const verdictSummary = useMemo(() => summarizeVerdictAnnotations(verdictAnnotations), [verdictAnnotations]);

    const onMapTypeChange = (mapType: number | undefined) => {
        setSelectedMapType(mapType);
    };

    const openAiSuggestion = (record: TestCase) => {

        setAiSuggestionRecord(record);
    };

    // --- Columns ---
    const columns = useMemo(() => getTestCaseColumns({
        activeKey: suiteNav.activeKey,
        urlSuiteId: suiteNav.urlSuiteId,
        environmentId: env.environmentId,
        pagination: testCaseList.pagination,
        searchFilters: testCaseList.searchFilters,
        selectedMapType,
        styles,
        navigate: suiteNav.navigate,
        sortInfo: testCaseList.sortInfo,
        openDetailBottomDrawer: modals.openDetailBottomDrawer,
        getBatchDetail: modals.getBatchDetail,
        handleConfirm: modals.handleConfirm,
        handleRunSingle: testCaseActions.handleRunSingle,
        handleLockScript: testCaseActions.handleLockScript,
        updateTestCaseAutomationLocally: testCaseList.updateTestCaseAutomationLocally,
        handleSearch: testCaseList.handleSearch,
        openTagEditor: modals.openTagEditor,
        openAiSuggestion,
        dependencyGraph,
        refreshTestCaseList: testCaseList.refreshTestCaseList,
        verdictMap,
    }), [suiteNav.activeKey, suiteNav.urlSuiteId, testCaseList.pagination, testCaseList.searchFilters, selectedMapType, styles, testCaseList.sortInfo, dependencyGraph, testCaseList.refreshTestCaseList, verdictMap]);

    const queueColumns = useMemo(() => getRunningQueueColumns(), []);

    const handleRowClickWithHighlight = useCallback((record: TestCase) => ({
        onClick: (e: React.MouseEvent) => {
            const target = e.target as HTMLElement;
            if (target.closest('.ant-dropdown-trigger') || target.closest('.ant-dropdown') || target.closest('.ant-dropdown-menu')) {
                return;
            }
            if (target.closest('.ant-popover')) {
                return;
            }

            testCaseActions.setSelectedRowKeys(prev =>
                prev.includes(record.Id) ? prev.filter(k => k !== record.Id) : [...prev, record.Id]
            );

            if (clickedCaseId === record.Id) {
                setClickedCaseId(null);
                setHighlightedCaseIds(new Set());
            } else {
                setClickedCaseId(record.Id);
                const related = new Set<string>();
                related.add(record.Id);
                const depInfo = dependencyGraph?.TestCases?.find(tc => tc.TestCaseId === record.Id);
                if (depInfo) {
                    depInfo.DependsOn?.forEach(id => related.add(id));
                    depInfo.ConsumedBy?.forEach(id => related.add(id));
                }
                setHighlightedCaseIds(related);
            }
        },
        style: {
            cursor: 'pointer',
            transition: 'background-color 0.2s',
        },
    }), [clickedCaseId, dependencyGraph, highlightedCaseIds, testCaseActions.setSelectedRowKeys]);

    const getRowClassName = useCallback((record: TestCase) => {
        const classes: string[] = [];
        const baseClass = testCaseActions.getRowClassName(record);
        if (baseClass) classes.push(baseClass);
        if (highlightedCaseIds.has(record.Id)) {
            classes.push(record.Id === clickedCaseId ? 'dep-highlight-clicked' : 'dep-highlight-related');
        }
        if (executionPlanExpandedIds.has(record.Id)) {
            classes.push('dep-highlight-expanded');
        }
        return classes.join(' ');
    }, [clickedCaseId, highlightedCaseIds, executionPlanExpandedIds, testCaseActions.getRowClassName]);

    const selectedCasesWithOutVars = useMemo(() => {
        if (!dependencyGraph?.TestCases) return [];
        return testCaseActions.selectedRowKeys.filter(key => {
            const depInfo = dependencyGraph.TestCases.find(tc => tc.TestCaseId === key);
            return (depInfo?.OutVariables?.length ?? 0) > 0;
        });
    }, [testCaseActions.selectedRowKeys, dependencyGraph]);

    const selectDependentCases = useCallback(() => {
        const newKeys = new Set(testCaseActions.selectedRowKeys as string[]);
        for (const key of selectedCasesWithOutVars) {
            const depInfo = dependencyGraph?.TestCases?.find(tc => tc.TestCaseId === key);
            if (depInfo?.ConsumedBy) {
                depInfo.ConsumedBy.forEach(id => newKeys.add(id));
            }
        }
        testCaseActions.setSelectedRowKeys([...newKeys]);
    }, [testCaseActions.selectedRowKeys, selectedCasesWithOutVars, dependencyGraph]);

    // --- Field configs ---
    const createFields: FieldConfig[] = useMemo(() => [
        { name: 'name', label: 'Test Suite Name', type: 'text', placeholder: 'Please enter a category name. eg: xxx Test Cases', rules: [{ required: true, message: 'Please enter a category name' }] },
        { name: 'description', label: 'Description', type: 'text', placeholder: 'Please enter description', rules: [{ required: true, message: 'Please enter description' }] },
    ], []);

    const batchFormFields: FieldConfig[] = useMemo(() => [{
        name: 'libraryIds', label: 'Test Suite', type: 'selectMultiple' as const,
        placeholder: 'Please select test case suites',
        rules: [{ required: true, message: 'Please select at least one test case suite' }],
        options: suiteNav.suiteOptions,
    }], [suiteNav.suiteOptions]);

    // P-Fix-SuiteFullTextSearch (2026-09-15): the "Full-text search" box is now
    // a server-side query (testCaseList.applyKeyword → backend Keyword filter
    // across TestId/TestName/Module/TestCaseDetail). The old client-side
    // filteredTestCases only filtered the CURRENT PAGE's 10 rows, so searching
    // a fragment that lived on another page (e.g. "94cd08") showed "No data".

    // --- Render ---
    return (
        <div className="site-page">
            {/* {!suiteNav.isDetailPage && <h1>Test Case Suite</h1>} */}
            <Flex className="site">
            {!suiteNav.isDetailPage && (
                <div className="leftPanel">
                    <ThemeTest
                        dropdownItems={suiteNav.navList}
                        activeKey={suiteNav.activeKey}
                        onNavClick={(item) => suiteNav.handleNavClick(
                            item as SuiteItem,
                            testCaseActions.setSelectedRowKeys,
                            testCaseList.setSearchFilters,
                            testCaseList.setPagination,
                        )}
                        onDeleteClick={modals.deleteTheme}
                        selectedId={typeof suiteNav.activeKey === 'object' && suiteNav.activeKey?.Id ? suiteNav.activeKey.Id : suiteNav.urlSuiteId}
                        onOpenCreateModal={() => suiteNav.setIsCreateModalOpen(true)}
                    />
                </div>
            )}

            <div className="rightPanel">
                {!suiteNav.isDetailPage && (
                    <div className="top">
                        <TopHead
                            statsInfo={suiteNav.statsInfo === null ? undefined : suiteNav.statsInfo}
                            onClickStat={testCaseList.handleStatClick}
                            onConfirm={() => suiteNav.refetch()}
                            onSetEnvironmentId={env.setEnvironmentId}
                            onLockedSearch={testCaseList.handleLockedSearch}
                            lockedSearchChecked={!!testCaseList.searchFilters.IsLockQuery}
                            accountCount={env.accountCount}
                            suiteName={suiteNav.currentSuiteName}
                            verdictSummary={verdictSummary}
                        />
                    </div>
                )}

                {/* UI Drift Recovery — collapsed into a toolbar button + badge
                    (P-Fix-BatchStandardize-StatusUI). The full-featured card
                    lives inside the Drawer rendered at the bottom of the page. */}

                {suiteNav.isDetailPage ? (
                    <Outlet />
                ) : (
                    <div className="table">
                        <div className="choose">
                            <div className="choose-left">
                                <Tooltip title="Test Suite — Combine test cases and manage dependencies">
                                    <h1 className="title">
                                        {suiteNav.currentSuiteName}
                                        <Button
                                            type="text"
                                            icon={<EditOutlined />}
                                            onClick={() => modals.setDrawerVisible(true)}
                                            className="suiteEditBtn"
                                        >
                                            Edit
                                        </Button>
                                    </h1>
                                </Tooltip>
                            </div>
                            <div className="choose-right">
                                <div className="button-container">
                                    <Space size={8} wrap>
                                        <Button type="text" size="small" icon={<FileExcelOutlined />} onClick={testCaseActions.handleExcel}>Export</Button>
                                        <Button type="text" size="small" icon={<PlusCircleOutlined />} onClick={() => modals.setIsCreateDrawerVisible(true)}>Create</Button>
                                        <Divider type="vertical" style={{ height: '24px', margin: '0 4px' }} />
                                        <Button type="text" size="small" icon={<DeleteOutlined />} onClick={testCaseActions.handleDeleteScript}>Remove</Button>
                                        <Button type="text" size="small" icon={<AppstoreOutlined />} onClick={() => modals.setIsBatchModalVisible(true)}>Associate</Button>
                                        <Divider type="vertical" style={{ height: '24px', margin: '0 4px' }} />
                                        <Button type="primary" size="small" icon={<PlayCircleOutlined />} className={PRIMARY_CTA_GRADIENT_CLASS} style={primaryCtaButtonStyle} loading={testCaseActions.isBatchRunning} onClick={testCaseActions.handleRunBatch}>{testCaseActions.isBatchRunning ? 'Running...' : 'Batch Run'}</Button>
                                        <Tooltip title="Bulk re-standardize ALL cases in this suite (standardize + resolver only): regenerate IntentHints with the latest prompt. Cases are NOT regenerated.">
                                            <Button type="text" size="small" icon={<ToolOutlined />} loading={batchStandardize.status === 'running'} onClick={handleBatchStandardize}>
                                                {batchStandardize.status === 'running' ? `Standardizing (${batchStandardize.stage || '...'})` : 'Batch Standardize'}
                                            </Button>
                                        </Tooltip>
                                        {stdBadge && (
                                            <Tooltip title="Batch Standardize status — per-case results and logs">
                                                <Button type="text" size="small" icon={<UnorderedListOutlined />} onClick={() => setIsBatchStdStatusOpen(true)}>
                                                    Status
                                                    <Badge count={stdBadge.count} color={stdBadge.color} overflowCount={999} style={{ marginLeft: 4 }} />
                                                </Button>
                                            </Tooltip>
                                        )}
                                        <Tooltip title="UI Drift Recovery — detect and recover UI element drift (badge = drifted case count)">
                                            <Button type="text" size="small" icon={<ThunderboltOutlined />} loading={driftCounts.status === 'running'} onClick={() => setIsDriftDrawerOpen(true)}>
                                                Drift Recovery
                                                {driftCounts.driftedCount != null && (
                                                    <Badge
                                                        count={driftCounts.driftedCount}
                                                        showZero
                                                        color={driftCounts.driftedCount > 0 ? '#faad14' : '#52c41a'}
                                                        overflowCount={999}
                                                        style={{ marginLeft: 4 }}
                                                    />
                                                )}
                                            </Button>
                                        </Tooltip>
                                        <Tooltip title="Run From Start — run all cases in this suite from the start (standardize steps first, then execute, overwriting previous writeback results). No selection needed.">
                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 12, color: '#595959' }}>
                                                RFS<Switch size="small" checked={isRunFromStartChecked} onChange={(checked) => setIsRunFromStartChecked(checked)} />
                                            </span>
                                        </Tooltip>
                                        <Divider type="vertical" style={{ height: '24px', margin: '0 4px' }} />
                                        <Tooltip title="Debug Mode — View variable pool, execution plan, and record video for failed cases">
                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 12, color: '#595959' }}>
                                                Debug<Switch size="small" checked={isSkipCasesChecked} onChange={(checked) => {
                                                    setIsSkipCasesChecked(checked);
                                                    const suiteId = suiteNav.urlSuiteId;
                                                    if (suiteId) {
                                                        getSuite(suiteId)
                                                            .then((suite) => {
                                                                return createOrUpdateSuite({
                                                                    id: suiteId,
                                                                    name: suite.Name,
                                                                    projectId: suite.ProjectId?.toString(),
                                                                    description: suite.Description,
                                                                    role: suite.Role,
                                                                    queueSize: suite.queueSize,
                                                                    runTime: suite.RunTime,
                                                                    testPhase: suite.TestPhase,
                                                                    isBVT: suite.IsBVT,
                                                                    debugMode: checked ? 1 : 0,
                                                                    enableLoginMutex: suite.EnableLoginMutex
                                                                });
                                                            })
                                                            .then(() => {

                                                            })
                                                            .catch((error) => {
                                                                console.error('Error updating DebugMode:', error);
                                                                setIsSkipCasesChecked(!checked);
                                                                message.error('Failed to update DebugMode');
                                                            });
                                                    }
                                                }} />
                                            </span>
                                        </Tooltip>
                                        <Tooltip title="Login Mutex — Queue same-account logins to prevent session conflicts">
                                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 12, color: '#595959' }}>
                                                Mutex<Switch size="small" checked={isLoginMutexChecked} onChange={(checked) => {
                                                    setIsLoginMutexChecked(checked);
                                                    const suiteId = suiteNav.urlSuiteId;
                                                    if (suiteId) {
                                                        getSuite(suiteId)
                                                            .then((suite) => {
                                                                return createOrUpdateSuite({
                                                                    id: suiteId,
                                                                    name: suite.Name,
                                                                    projectId: suite.ProjectId?.toString(),
                                                                    description: suite.Description,
                                                                    role: suite.Role,
                                                                    queueSize: suite.queueSize,
                                                                    runTime: suite.RunTime,
                                                                    testPhase: suite.TestPhase,
                                                                    isBVT: suite.IsBVT,
                                                                    debugMode: suite.DebugMode,
                                                                    enableLoginMutex: checked
                                                                });
                                                            })
                                                            .then(() => {
                                                            })
                                                            .catch((error) => {
                                                                console.error('Error updating LoginMutex:', error);
                                                                setIsLoginMutexChecked(!checked);
                                                                message.error('Failed to update LoginMutex');
                                                            });
                                                    }
                                                }} />
                                            </span>
                                        </Tooltip>
                                        <Tooltip title="Execution Plan — Auto-resolve dependencies and variable flow">
                                            <Button type="text" size="small" icon={<ApartmentOutlined />} onClick={() => setIsDynamicExecutionPlanOpen(true)}>Execution Plan</Button>
                                        </Tooltip>
                                        <Tooltip title="Global Variable — Cross-case shared runtime variables">
                                            <Button type="text" size="small" icon={<GlobalOutlined />} onClick={() => setIsGlobalVariableOpen(true)} disabled={hasActiveRuns}>Variable</Button>
                                        </Tooltip>
                                        <Tooltip title="Element Alias Dictionary — Manage element aliases for this project">
                                            <Button type="text" size="small" icon={<BlockOutlined />} onClick={() => setAliasListVisible(true)}>Alias Dict</Button>
                                        </Tooltip>
                                        <Tooltip title="Re-run Precheck — Re-execute the runtime executability precheck for precheck-failed cases (auto-unblocks cases that now pass)">
                                            <Button type="text" size="small" icon={<ReloadOutlined />} onClick={() => setIsPrecheckRerunOpen(true)}>Re-run Precheck</Button>
                                        </Tooltip>
                                        {isSkipCasesChecked && (
                                            <>
                                                <Button
                                                    type="text"
                                                    size="small"
                                                    icon={<BugOutlined />}
                                                    onClick={debugInfo.openDrawer}
                                                >
                                                    Info
                                                    {debugInfo.unreadCount > 0 && (
                                                        <Badge count={debugInfo.unreadCount} size="small" style={{ marginLeft: 4 }} />
                                                    )}
                                                </Button>
                                            </>
                                        )}
                                    </Space>
                                </div>
                            </div>
                        </div>

                        <div style={{ padding: '0 16px', marginBottom: 4 }}>
                            <Input.Search
                                allowClear
                                size="small"
                                placeholder="Full-text search..."
                                style={{ width: '100%' }}
                                value={caseSearchKeyword}
                                onChange={(e) => {
                                    setCaseSearchKeyword(e.target.value);
                                    // Clearing the input must also clear the applied
                                    // server-side keyword, not just the box text.
                                    if (!e.target.value && testCaseList.keyword) {
                                        testCaseList.applyKeyword('');
                                    }
                                }}
                                onSearch={(v) => testCaseList.applyKeyword(v)}
                            />
                        </div>

                        <StatisticsInfo releaseVersion="all" mapType={selectedMapType} onMapTypeChange={onMapTypeChange} />

                        <DebugInfoDrawer
                            open={debugInfo.isDrawerOpen}
                            onClose={debugInfo.closeDrawer}
                            entries={debugInfo.debugInfoEntries}
                            unreadCount={debugInfo.unreadCount}
                            isLoading={debugInfo.isLoading}
                            debugInfoLevel={debugInfo.debugInfoLevel}
                            minSeverity={debugInfo.minSeverity}
                            onSeverityChange={debugInfo.setMinSeverity}
                            onMarkAsRead={() => {
                                const ids = debugInfo.debugInfoEntries
                                    .filter((e) => !(e as any)._isRead)
                                    .map((e) => e.Id);
                                if (ids.length > 0) debugInfo.handleMarkAsRead(ids);
                            }}
                            onClearAll={debugInfo.handleClearAll}
                        />

                        <div className={styles.tableWrapper}>
                            <div className={styles.tableContainer}>
                                <Table<TestCase>
                                    className={`${styles.customTable} ${styles.fixedRowHeight} expanded-row-full-height`}
                                    columns={(columns as any).filter((c: any) => !c.hidden)}
                                    dataSource={testCaseList.testCases}
                                    rowKey={(record) => record.Id}
                                    pagination={false}
                                    scroll={{ x: 'max-content', y: 'calc(125vh - 436px)' }}
                                    bordered
                                    rowSelection={testCaseActions.rowSelection}
                                    onChange={testCaseList.handleTableChange}
                                    onRow={handleRowClickWithHighlight}
                                    rowClassName={getRowClassName}
                                    style={{ flex: 1, minHeight: 0 }}
                                    locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No Data" /> }}
                                />
                            </div>
                            {selectedCasesWithOutVars.length > 0 && (
                                <div style={{ padding: '8px 16px', background: '#fffbe6', fontSize: '12px' }}>
                                    ⚠️ {selectedCasesWithOutVars.length} case(s) have Out variables.{' '}
                                    <a onClick={selectDependentCases}>Select dependent cases too?</a>
                                </div>
                            )}
                            <div className={styles.paginationBar}>
                                <CustomPagination
                                    align="end"
                                    className="site-pagination"
                                    current={testCaseList.pagination.current}
                                    pageSize={testCaseList.pagination.pageSize}
                                    total={testCaseList.pagination.total}
                                    onChange={testCaseList.handlePageChange}
                                    showSizeChanger={true}
                                    showQuickJumper={false}
                                    showTotal={(total) => `Total ${total} items`}
                                />
                            </div>
                        </div>
                    </div>
                )}
            </div>

            <RunningQueueAccordion
                styles={styles}
                isExpanded={runningQueue.isAccordionExpanded}
                setIsExpanded={runningQueue.setIsAccordionExpanded}
                runningCount={runningQueue.getRunningCount()}
                totalCount={runningQueue.getTotalCount()}
                isLoading={runningQueue.isLoading}
                isError={runningQueue.isError}
                data={runningQueue.runningQueueData}
                columns={queueColumns}
                rowSelection={runningQueue.runningQueueRowSelection}
                selectedQueueRowKeys={runningQueue.selectedQueueRowKeys}
                onForceRun={runningQueue.handleForceRunQueue}
                onCancelRun={runningQueue.handleCancelQueueRun}
                onRefresh={runningQueue.handleRefresh}
            />

            <BottomDetailDrawer
                open={modals.bottomDrawer.open}
                title={modals.bottomDrawer.title}
                content={modals.bottomDrawer.content}
                styles={styles}
                onClose={() => modals.setBottomDrawer(prev => ({ ...prev, open: false }))}
            />

            {/* Batch Standardize per-case status (P-Fix-BatchStandardize-StatusUI) */}
            <BatchStandardizeDrawer
                open={isBatchStdStatusOpen}
                onClose={() => setIsBatchStdStatusOpen(false)}
                status={batchStandardize.status}
                stage={batchStandardize.stage}
                startedAt={batchStandardize.startedAt}
                finishedAt={batchStandardize.finishedAt}
                error={batchStandardize.error}
                logs={batchStandardize.logs}
                caseCount={batchStandardize.caseCount}
                cases={testCaseList.testCases}
            />

            {/* UI Drift Recovery — full card moved into a Drawer; the toolbar
                button + badge stay visible (P-Fix-BatchStandardize-StatusUI).
                forceRender keeps the card mounted from page load so its
                counts (badge source) are fetched immediately. Width 560 so
                the card rows and the page-change-reasons panel below fit
                without cramped wrapping. */}
            <Drawer
                title="UI Drift Recovery"
                width={560}
                open={isDriftDrawerOpen}
                onClose={() => setIsDriftDrawerOpen(false)}
                forceRender
            >
                <DriftRecoveryCard
                    getEnvironmentId={() => env.environmentId}
                    style={{ marginBottom: 0 }}
                    onCountsChange={setDriftCounts}
                    onRecovered={() => {
                        suiteNav.refetch();
                        const suiteId =
                            typeof suiteNav.activeKey === 'object' && suiteNav.activeKey?.Id
                                ? suiteNav.activeKey.Id
                                : suiteNav.urlSuiteId;
                        if (suiteId) testCaseList.fetchTestCases(String(suiteId));
                    }}
                />
                {/* Page-level "why" panel: the element changes the last census
                    diff recorded, grouped by page (read-only, no re-probe). */}
                <UiDriftReasons
                    projectId={String(getProjectIdFromUrlOrStorage(window.location.search) ?? '')}
                    style={{ marginTop: 12 }}
                />
            </Drawer>

            <TagNameEditor
                open={modals.tagEditor.open}
                tagName={modals.tagEditor.tagName}
                position={modals.tagEditor.position}
                onTagNameChange={(v) => modals.setTagEditor(prev => ({ ...prev, tagName: v }))}
                onCancel={() => modals.setTagEditor(prev => ({ ...prev, open: false }))}
                onConfirm={modals.handleCreateOrUpdateTag}
            />

            <ModalGroup
                deleteModalOpen={modals.deleteModal.open}
                onDeleteCancel={() => modals.setDeleteModal({ open: false, themeId: null })}
                onDeleteConfirm={modals.handleDelete}
                settingsDrawerVisible={modals.isDrawerVisible}
                onSettingsClose={() => modals.setDrawerVisible(false)}
                onSettingsSave={modals.handleSave}
                settingsInitialValues={modals.drawerInitialValues}
                statusModalOpen={modals.statusModal.open}
                statusData={modals.statusModal.data}
                onStatusCancel={() => modals.setStatusModal({ open: false, data: [] })}
                createSuiteOpen={suiteNav.isCreateModalOpen}
                createSuiteFields={createFields}
                createSuiteValues={modals.createSuiteValues}
                onCreateSuiteOk={async (values) => {
                    const success = await modals.handleCreateModalOk(values);
                    if (success) suiteNav.setIsCreateModalOpen(false);
                }}
                onCreateSuiteCancel={() => suiteNav.setIsCreateModalOpen(false)}
                onCreateSuiteChange={(values) => modals.setCreateSuiteValues(values)}
                batchModalVisible={modals.isBatchModalVisible}
                batchFormFields={batchFormFields}
                batchFormValues={modals.batchFormValues}
                onBatchOk={async (values) => {
                    await testCaseActions.handleBatchAddToSuite(values);
                    modals.setIsBatchModalVisible(false);
                }}
                onBatchCancel={() => modals.setIsBatchModalVisible(false)}
                onBatchChange={(values) => modals.setBatchFormValues(values)}
                confirmModalType={modals.confirmModal.type}
                selectedTestCase={modals.confirmModal.testCase}
                breakingChangeData={modals.confirmModal.breakingChangeData}
                onConfirmApply={modals.handleApply}
                onConfirmSaveDraft={modals.handleSaveDraft}
                onConfirmCancel={() => modals.setConfirmModal({ type: null, testCase: null, breakingChangeData: null })}
                createDrawerVisible={modals.isCreateDrawerVisible}
                onCreateDrawerClose={() => modals.setIsCreateDrawerVisible(false)}
                onCreateDrawerSubmit={async (values) => {
                    const success = await testCaseActions.handleCreateTestCase(values);
                    if (success) modals.setIsCreateDrawerVisible(false);
                }}
            />

            <DynamicExecutionPlanDrawer
              open={isDynamicExecutionPlanOpen}
              onClose={() => {
                setIsDynamicExecutionPlanOpen(false);
                setExecutionPlanExpandedIds(new Set());
                testCaseActions.resetBatchRunId();
              }}
              suiteId={suiteNav.urlSuiteId ?? ''}
              batchRunId={testCaseActions.batchRunId || undefined}
              onViewTrace={() => {
                setTracePanelVisible(true);
              }}
              onNavigateToCase={(testCaseId) => {
                window.open(buildCaseDetailUrl({
                    caseId: testCaseId,
                    projectId: getProjectIdFromUrlOrStorage(window.location.search),
                    suiteId: suiteNav.urlSuiteId,
                    environmentId: env.environmentId,
                }), '_blank');
              }}
              onExpandedCasesChange={(caseIds) => {
                setExecutionPlanExpandedIds(new Set(caseIds));
              }}
            />
            <ExecutionTracePanel
              visible={tracePanelVisible}
              onClose={() => {
                setTracePanelVisible(false);
              }}
            />
            <GlobalVariableModal
              visible={isGlobalVariableOpen}
              onClose={() => setIsGlobalVariableOpen(false)}
              suiteId={suiteNav.urlSuiteId ?? ''}
              environmentId={env.environmentId}
            />
            <ElementAliasListPage
              projectId={String(getSelectedProject() || 0)}
              visible={aliasListVisible}
              onClose={() => setAliasListVisible(false)}
            />
            <AiSuggestionModal
              visible={!!aiSuggestionRecord}
              onClose={() => setAiSuggestionRecord(null)}
              testCaseName={aiSuggestionRecord?.TestName || ''}
              testCaseId={aiSuggestionRecord?.Id || null}
              suiteId={suiteNav.urlSuiteId || null}
            />
            <PrecheckRerunModal
              visible={isPrecheckRerunOpen}
              onClose={() => setIsPrecheckRerunOpen(false)}
              projectId={getSelectedProject() || 0}
              onSuccess={testCaseList.refreshTestCaseList}
            />
            </Flex>
        </div>
    );
};

export default Site;
