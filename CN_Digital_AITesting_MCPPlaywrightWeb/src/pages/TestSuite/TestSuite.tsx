import React, {
    useState,
    useCallback,
    useEffect,
    useMemo,
    type Key,
} from 'react';
import {
    Flex,
    Table,
    Button,
    message,
    Tooltip,
    Input,
    Select,
    Tag,
    Empty,
    Dropdown,
    Menu,
    Space,
    Divider,
    Modal,
    Spin,
    Checkbox,
    Card,
} from 'antd';
import { useLocation, Outlet, useNavigate } from 'react-router-dom';
import { CustomPagination } from '../../components/CustomPagination/CustomPagination';
import { PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';

// import ThemeTest from './components/themeTest/themeTest';
import TopHead from './components/topHead/topHead';
import SearchPanel from './components/SearchPanel/SearchPanel';
import DriftRecoveryCard from '@/components/DriftRecoveryCard';
// import CustomModal from '@/components/CustomModal/CustomModal';
import SettingsDrawer from './components/settingDrawer/SettingDrawer';
import StatusModal from './components/StatusModal/StatusModal';
import ActionModal from '../../components/CommonActionModal/ActionModal';
import StatisticsInfo from '../Library/components/StatisticsInfo';
import ConfirmModalCreate from '../Library/components/ConfirmModal/ConfirmModal_create';
import ConfirmModalDU from '../Library/components/ConfirmModal/ConfirmModal_DU';
import CreateTestCaseDrawer from '@/components/CreateTestCaseDrawer';
import { useProjectDefaultPlatform } from '@/hooks/useProjectDefaultPlatform';
import back from '@/assets/icon/back.png';
import setting from '../../assets/icon/setting.png';

import './index.less';
import { createStyles } from 'antd-style';
import {
    CreateTestGroupRunHistory,
    gestSuiteetTestCaseQueueList,
    getLiveRuns,
    suiteCreate,
    getSuiteList,
    GetGroupTestCasePageList,
    createSuiteUpdate,
    createTestCaseRunBatch,
    createTestCaseRun,
    lockTestCaseQuery,
    getTestCaseRunBatchDetailList,
    suiteDeleteTestCase,
    // getAccount,
    unLock,
    cancelRunTestcase,
    addTestCaseToSuiteFromLibrary,
    getLibraryGet,
    createOrUpdateTest,
    getTestCaseByBreakingChangeId,
    TestCaseApply,
    TestCaseSaveDraft,
    GetListJsonEnvironment,
    GetPageListJsonAgentAccountSecret,
    getAiSuggestion,
} from '@/api/projectApi';
// Spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 6 SubTask 6.1
// Suite-level harness entry points + diagnostic closed-loop APIs.
import {
    runSuite as harnessRunSuite,
    runCase as harnessRunCase,
    reProbe as harnessReProbe,
    getHarnessJobStatus,
    HARNESS_SUITE_STRATEGY_ITEMS,
    type HarnessSuiteStrategy,
    type HarnessJobStatus,
    parseDiagnosticReport,
} from '@/api/harnessService';
import { useQuery } from 'react-query';
import {
    DeleteOutlined,
    ThunderboltOutlined,
    LinkOutlined,
    CaretRightOutlined,
    LockOutlined,
    EllipsisOutlined,
    PlayCircleOutlined,
    DownOutlined,
    RedoOutlined,
    ExclamationCircleOutlined,
    StopOutlined,
    CloseOutlined,
    RightSquareOutlined,
    BugOutlined,
    ToolOutlined,
    FileSearchOutlined,
    PlusOutlined,
} from '@ant-design/icons';
import type { TableRowSelection } from 'antd/es/table/interface';
import { useSearchParams } from 'react-router-dom';
import dayjs from 'dayjs';
// import NoEditDrawer from './components/settingDrawer/NoEditDrawer';

// 定义 RowSelection 类型
type RowSelection<T> = TableRowSelection<T>;

const useStyle = createStyles(({ prefixCls, css }) => ({
    customTable: css`
    && {
      .${prefixCls}-table-container {
        padding-bottom: 10px;
        /* 设置固定高度以触发滚动条 */
        // height: calc(100vh - 300px); /* 根据实际布局调整 */
        overflow: auto; /* 确保内容溢出时显示滚动条 */

        /* Firefox 滚动条 */
        scrollbar-width: thin;
        scrollbar-color: #eaeaea transparent;

        /* Webkit 滚动条 (Chrome/Safari) */
        &::-webkit-scrollbar {
          width: 8px;
          height: 8px;
        }
        &::-webkit-scrollbar-track {
          background: transparent;
        }
        &::-webkit-scrollbar-thumb {
          background-color: #eaeaea;
          border-radius: 4px;
          &:hover {
            background-color: #c1c1c1;
          }
        }
          
    }
  `,
    blueLink: css`
    color: var(--oneforma-purple);
    text-decoration: underline;
    cursor: pointer;
    margin-left: 10px;
  `,
    fixedRowHeight: css`
    .ant-table-tbody > tr > td {
      height: 40px;
      padding: 8px 16px;
    }
  `,
    truncatedContent: css`
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    text-overflow: ellipsis;
    max-height: 40px;
    line-height: 1.2;
  `,
    richTextContent: css`
    max-width: 650px;
    max-height: 400px;
    overflow: auto;

    p {
      margin: 4px 0;
    }
    ul,
    ol {
      padding-left: 20px;
      margin: 4px 0;
    }
    li {
      margin: 2px 0;
    }
  `,
    darkModal: css`
    :global(.ai-testing-modal-content) {
      max-width: 500px !important;
      background-color: #333 !important;
      color: #fff !important;

      :global(.ant-tooltip-inner) {
        max-width: 500px !important;
        white-space: normal;
        word-wrap: break-word;
      }
    }
  `,
    // 自定义向上展开的手风琴样式（层级需高于表格 fixed 操作列，避免 Running Queue 被遮挡）
    accordionContainer: css`
    position: fixed;
    bottom: 0px;
    right: 0px;
    z-index: 500;
    transition: all 0.3s ease;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
    border-radius: 8px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    background-color: rgba(255, 255, 255, 0.95);
    border: 1px solid #e8e8e8;
    box-sizing: border-box;
    min-width: 0;
  `,
    accordionHeader: css`
    padding: 12px 16px;
    background: #f0f2f5;
    border-radius: 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    cursor: pointer;
    z-index: 2;
    font-size: 16px;
    font-weight: 600;
  `,
    accordionContent: css`
    overflow: auto;
    transition: max-height 0.3s ease;
    background: white;
    flex: 1;
    display: flex;
    flex-direction: column;
  `,
    accordionTitle: css`
    display: flex;
    justify-content: space-between;
    align-items: center;
    width: 100%;
    min-width: 0;
    gap: 8px;

    > span:first-of-type {
      flex: 1;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .count {
      padding-left: 30px;
      color: #52c41a;
      font-weight: bold;
    }
  `,
    runningQueueTable: css`
    height: 100%;
    flex: 1;

    .${prefixCls}-table-container {
      height: 100%;

      .${prefixCls}-table-body {
        max-height: none !important;
      }
    }
  `,
    // 新增：限制三行高度的样式
    threeLineHeight: css`
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
    overflow: hidden;
    white-space: pre-wrap;
  `,
    // 新增底部弹框样式
    bottomDrawer: css`
    position: fixed;
    bottom: 0;
    left: 0;
    right: 0;
    z-index: 19999;
    background: white;
    box-shadow: 0 -4px 12px rgba(0, 0, 0, 0.15);
    border-radius: 12px 12px 0 0;
    transition: transform 0.3s ease-out;
    transform: translateY(100%);
    width: 65%;
    margin: 0 auto;
    min-height: 350px;
    overflow: hidden;
    display: flex;
    flex-direction: column;

    &.open {
      transform: translateY(0);
    }
  `,
    bottomDrawerHeader: css`
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 16px 24px;
    background: #f0f2f5;
    border-bottom: 1px solid #e8e8e8;
    font-size: 18px;
    font-weight: 600;
  `,
    bottomDrawerCloseBtn: css`
    cursor: pointer;
    color: #999;
    font-size: 20px;
    transition: color 0.2s;

    &:hover {
      color: #333;
    }
  `,
    tableWrapper: css`
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
    `,
    /** 仅包裹表格，分页放在外层，避免 overflow:hidden + height:100% 把分页裁掉 */
    tableContainer: css`
        flex: 1;
        min-height: 0;
        overflow: hidden;
        display: flex;
        flex-direction: column;

        .${prefixCls}-table-wrapper {
          flex: 1;
          min-height: 0;
          overflow: hidden;
          display: flex;
          flex-direction: column;
        }

        .${prefixCls}-table {
          flex: 1;
          min-height: 0;
          display: flex;
          flex-direction: column;
          overflow: hidden;
        }

        .${prefixCls}-table-container {
            flex: 1;
            min-height: 0;
            overflow: auto;
            padding-bottom: 10px;
            scrollbar-width: thin;
            scrollbar-color: #eaeaea transparent;
            &::-webkit-scrollbar { width: 8px; height: 8px; }
            &::-webkit-scrollbar-track { background: transparent; }
            &::-webkit-scrollbar-thumb {
            background-color: #eaeaea;
            border-radius: 4px;
            &:hover { background-color: #c1c1c1; }
            }
        }
    `,
    paginationBar: css`
      flex-shrink: 0;
      width: 100%;
      background: #fff;
      /* 底部 Running Queue 固定宽约 60%，为页码留出右侧空间避免遮挡 */
      padding-right: min(60vw, 960px);
      box-sizing: border-box;
    `,

    bottomDrawerContent: css`
    flex: 1;
    overflow: auto;
    padding: 24px;
    background: white;
    font-size: 20px;
    white-space: pre-wrap;
    word-wrap: break-word;
    line-height: 2;

    p {
      margin: 12px 0;
      line-height: 2.6;
    }

    ul,
    ol {
      padding-left: 24px;
      margin: 12px 0;

      li {
        margin: 8px 0;
      }
    }

    pre {
      background: #f5f5f5;
      padding: 12px;
      border-radius: 4px;
      overflow: auto;
      margin: 12px 0;
    }

    code {
      font-family:
        'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
      background: #f5f5f5;
      padding: 2px 6px;
      border-radius: 4px;
      font-size: 14px;
    }
  `,
}));

// 测试用例接口定义
interface TestCase {
    Id: string;
    AccountId: string;
    LibraryId: string;
    SuiteId: null | string;
    TestId: string;
    TestName: string;
    Module: string;
    Priority?: number;
    Status: string;
    ExpectedResult: string;
    ActualResult: string;
    TestCaseDetail: string;
    BatchDetailId: null | string;
    RunStatus: string;
    RunResult: string;
    BaseModifyTime: string;
    IsLockQuery: boolean;
    TestPhase?: string;
    MapType?: number;
    BrckingChangeId?: string;
    IsAutomation?: number;
    Role?: string;
    Tag?: string;
    StartRunTime?: string;
    PostResult?: string;
    Preconditions?: string;
    RequestResolution?: string;
    NewCreate?: number;
    // P5-UiDrift: per-case drift verdict from the precheck write-back
    // ("changed" | "unchanged" | "not_checked"; legacy "drifted"/"clean"
    // mapped on read) + human-readable diff.
    UiDriftStatus?: string;
    UiDriftDetail?: string;
    // Versioned UI-drift triage: baseline version the verdict targets.
    DriftBaselineVersion?: string;
}

// 统一使用OTPKey作为属性名
interface DrawerFormValues {
    id: string;
    name: string;
    description: string;
    role: string;
    queueSize: string;
    projectId: string;
    isBVT?: boolean;
    testPhase?: string;
}

interface Associate {
    Id: number | string;
    Name: string;
}

interface SuiteItem {
    Id: string;
    ProjectId: string;
    Name: string;
    URL: string;
    Role: string;
    SiteMap: string;
    SiteMapPath: string;
    AccountName: string;
    Password: string;
    OTPKey: string;
    WorkFlowId: string;
    Count: number;
    Pass: number;
    Fail: number;
    Pending: number;
    Running: number;
    BaseCreateTime: string;
    QueueSize: string;
    Maxmum: number;
    Description: string;
    RunTime?: string;
    IsBVT?: boolean;
    TestPhase?: string;
}

// 新增统计信息接口
// interface StatsInfo {
//     Id: string;
//     Count: number;
//     Pass: number;
//     Fail: number;
//     Pending: number;
//     BaseModifyTime: string;
//     Description: string;
//     RunTime?: string;
// }

interface statusCase {
    TestSteps: string;
    ExpectResult: string;
    ActualResult: string;
    TestCase?: any;
    Url?: string;
    Id?: string;
}

// 新增：队列数据接口定义（假设SuiteName已添加到API返回）
interface QueueItem {
    ProjectId: string;
    AccountId: string;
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
    RunGuid: string;
    PostResult: string;
    IsLockQuery: boolean;
    BaseVersion: number;
    BaseModifyTime: string;
    BaseModifierId: number;
    BaseCreateTime: string;
    BaseCreatorId: number;
    StartRunTime: string;
    EndRunTime: string;
    Id: string;
    Token: string | null;
    SuiteName?: string; // 新增SuiteName字段
    EnvironmentName: string;
    EnvironmentId: string;
}

// 运行队列项接口
interface RunningQueueItem {
    key: string;
    testCaseId: string;
    suite: string;
    testCaseName: string;
    module: string;
    status: string;
    StartRunTime: string;
    EndRunTime: string;
    // 新增跳转相关ID
    runLogId?: string;
    batchRunId?: string;
    Id: string;
    EnvironmentId: string;
    EnvironmentName: string;
}

// Task 11: 实时运行项接口 — Suite首页"Live Runs / 实时运行"卡片
// 字段与后端 LiveRunItem (TestCaseRunHistoryEntityService.cs) 一致 (PascalCase)
interface LiveRunItem {
    Id: number;
    TestCaseId: number;
    SuiteId: number;
    Module: string;
    RunGuid: string;
    StartRunTime: string | null;
    BaseModifyTime: string | null;
    TestName: string;
    SuiteName: string;
}

// 新增字段到表单值接口
// interface NoEditDrawerFormValues {
//   id: string,
//   name: string,
//   projectId: string,
//   url: string,
//   role: string,
//   sitemap: string,
//   siteMapPath?: string;
//   accountName: string,
//   password: string,
//   libraryId: string,
// }

const TestSuite: React.FC = () => {
    const { styles } = useStyle();
    const location = useLocation();
    const isDetailPage = location.pathname.includes('/Detail');
    const routeState = location.state as {
        groupId?: string;
        groupName?: string;
        testCaseIds?: string[];
    } | null;
    const stateGroupId = routeState?.groupId || '';
    const stateGroupName = (routeState?.groupName || '').trim();
    const stateTestCaseIds = Array.isArray(routeState?.testCaseIds)
        ? routeState.testCaseIds
            .map((id) => String(id).trim())
            .filter((id) => id)
        : [];
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();

    // P0-4 创建默认值继承：当前项目 App 渠道配置 → 抽屉默认平台（未配置为 undefined，抽屉回落 Web）
    const defaultPlatform = useProjectDefaultPlatform();

    // 从路由参数中获取suiteId
    const [urlSuiteId, setUrlSuiteId] = useState<string | null>(null);

    // 当前激活的导航项
    const [activeKey, setActiveKey] = useState<SuiteItem | string>('1');

    // 新增状态：当前选中主题的名称
    const [currentSuiteName, setCurrentSuiteName] =
        useState<string>('Test Case Suite');

    useEffect(() => {
        if (stateGroupName) {
            setCurrentSuiteName(stateGroupName);
        }
    }, [stateGroupName]);

    // 新增：搜索参数状态
    const [searchFilters, setSearchFilters] = useState<{
        testCaseId: string;
        testCaseName: string;
        module: string;
        priority: string;
        teststep: string;
        status: string;
        testDateStart: string;
        testDateEnd: string;
        runResult: string;
        libraryId: string;
        IsLockQuery?: boolean;
        isAutomation?: string | string[];
    }>({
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
        isAutomation: [],
        // IsLockQuery 不包含在初始状态中，因为它是可选的
    });

    // 新增：统计信息状态
    const [statsInfo, setStatsInfo] = useState<{
        Count: number;
        Pass: number;
        Fail: number;
        Pending: number;
    } | null>(null);

    // StatisticsInfo 相关状态
    const [selectedVersion] = useState<string>('V1.0.1'); // 默认版本
    const [selectedMapType, setSelectedMapType] = useState<number | undefined>(
        undefined,
    ); // 选中的类型

    // 处理 mapType 变化
    const onMapTypeChange = (mapType: number | undefined) => {
        setSelectedMapType(mapType);
        // 当 mapType 变化时，重新获取数据
        // 触发数据刷新
        if (activeKey && typeof activeKey === 'object' && activeKey.Id) {
            fetchTestCases(activeKey.Id);
        }
    };

    // 弹框状态
    // const [isModalOpen, setIsModalOpen] = useState(false);
    const [isStatusOpen, setIsStatusOpen] = useState(false);
    const [testCases, setTestCases] = useState<TestCase[]>([]);

    // Versioned UI-drift triage (spec: versioned-baseline-drift-triage):
    // current drift-verdict baseline version for the UI Drift Recovery card —
    // the mode (most frequent non-empty value) of the suite members'
    // DriftBaselineVersion, so the card shows the version the verdicts target.
    const driftBaselineVersion = useMemo(() => {
        const counts = new Map<string, number>();
        testCases.forEach((tc) => {
            const v = (tc.DriftBaselineVersion || '').trim();
            if (!v) return;
            counts.set(v, (counts.get(v) ?? 0) + 1);
        });
        let best = '';
        let bestCount = 0;
        counts.forEach((count, version) => {
            if (count > bestCount) {
                best = version;
                bestCount = count;
            }
        });
        return best;
    }, [testCases]);

    // ── Spec: restore-llm-fallback-with-throttling-and-incremental-harness
    // Task 6 SubTask 6.1 — suite-level harness job + diagnostic modal state.
    // harnessJobStatus: null when no harness job is running. Non-null while a
    //   "Harness Suite" / "Re-probe Source" / "Harness This Case" job is in
    //   progress (polls /api/Harness/Status/{jobId} every 2s).
    // harnessJobLabel: short human label shown in the button area ("Harness Suite..." etc).
    // diagnosticModalCase: the failed-case row the user clicked "Diagnostic Report"
    //   on. Null when the modal is closed.
    // diagnosticReport: parsed DiagnosticReport JSON (from getAiSuggestion) —
    //   { what_failed, why_it_failed, quick_fix, timeline }.
    // diagnosticLoading: spinner state while fetching the diagnostic report.
    const [harnessJobStatus, setHarnessJobStatus] = useState<HarnessJobStatus | null>(null);
    const [harnessJobLabel, setHarnessJobLabel] = useState<string>('');
    const [diagnosticModalCase, setDiagnosticModalCase] = useState<TestCase | null>(null);
    const [diagnosticReport, setDiagnosticReport] = useState<any>(null);
    const [diagnosticLoading, setDiagnosticLoading] = useState(false);
    const [harnessPollTimer, setHarnessPollTimer] = useState<ReturnType<typeof setInterval> | null>(null);
    // Spec Task 15.6: when true, "Harness Suite" dropdown strategies skip
    // fresh cases (BaseModifyTime <= IntentHintObtainedAt) and only
    // re-standardize cases modified since the last harness run. Persisted
    // across strategy changes so the user can toggle once and try multiple
    // strategies. Passed to runSuite as the StaleOnly body field.
    const [harnessStaleOnly, setHarnessStaleOnly] = useState(false);

    // 控制右侧弹框的显示
    const [isDrawerVisible, setDrawerVisible] = useState(false);
    // const [noEditDrawerVisible, setNoEditDrawerVisible] = useState(false);
    // const [noEditInitialValues, setNoEditInitialValues] = useState<Partial<NoEditDrawerFormValues>>({
    //   id: '',
    //   name: '',
    //   projectId: '',
    //   url: '',
    //   role: '',
    //   sitemap: '',
    //   siteMapPath: '',
    //   accountName: '',
    //   password: '',
    // });

    // 表格选中行状态
    const [selectedRowKeys, setSelectedRowKeys] = useState<Key[]>([]);
    const [statusData, setStatusData] = useState<statusCase[]>([]);

    // 新增：创建测试套件弹框状态
    const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
    const [createFormValues, setCreateFormValues] = useState({
        name: '',
        description: '',
    });

    // 新增: Associate Suite弹框
    const [isBatchModalVisible, setIsBatchModalVisible] = useState(false);

    // ConfirmModal相关状态
    const [isCreateModalVisible, setIsCreateModalVisible] = useState(false);
    const [isUpdateModalVisible, setIsUpdateModalVisible] = useState(false);
    const [isDeleteModalVisible, setIsDeleteModalVisible] = useState(false);
    const [selectedTestCase, setSelectedTestCase] = useState<TestCase | null>(
        null,
    );
    const [breakingChangeData, setBreakingChangeData] = useState<any>(null);

    // 手风琴展开状态
    const [isAccordionExpanded, setIsAccordionExpanded] = useState(false);

    // 新增：队列数据状态
    const [runningQueueData, setRunningQueueData] = useState<RunningQueueItem[]>(
        [],
    );

    // 新增状态：管理选中队列行
    const [selectedQueueRowKeys, setSelectedQueueRowKeys] = useState<any[]>([]);
    const [selectedQueueList, setSelectedQueueList] = useState<any[]>([]);

    // 添加底部弹框状态
    const [bottomDrawerVisible, setBottomDrawerVisible] = useState(false);
    const [bottomDrawerTitle, setBottomDrawerTitle] = useState('');
    const [bottomDrawerContent, setBottomDrawerContent] = useState('');
    const [isTagNameDrawerVisible, setIsTagNameDrawerVisible] = useState(false);
    const [tagName, setTagName] = useState('');
    const [recordId, setRecordId] = useState('');
    const [drawerPosition, setDrawerPosition] = useState({ top: 0, left: 0 });
    const [environmentId, setEnvironmentId] = useState<string>('');
    // createnew功能
    const [isCreateDrawerVisible, setIsCreateDrawerVisible] = useState(false);
    const [accountCount, setAccountCount] = useState<number>(0);

    // 打开抽屉时设置 record 的 tag
    const openDrawer = (record: any, event?: React.MouseEvent) => {
        if (event) {
            // 使用currentTarget获取绑定事件的元素，而不是被点击的子元素
            const element = event.currentTarget as HTMLElement;
            const rect = element.getBoundingClientRect();
            const scrollTop =
                window.pageYOffset || document.documentElement.scrollTop;
            const scrollLeft =
                window.pageXOffset || document.documentElement.scrollLeft;

            setDrawerPosition({
                top: rect.bottom + scrollTop + 100, // 在标签下方15px处显示
                left: rect.left + scrollLeft + 100,
            });
        }
        setTagName(record.Tag);
        setRecordId(record.Id);
        setIsTagNameDrawerVisible(true);
    };
    // 控制标签抽屉的显示和隐藏
    const toggleTagNameDrawer = (visible: boolean) => {
        setIsTagNameDrawerVisible(visible);
    };
    const handleCreateOrUpdateTest = async () => {
        try {
            const response: any = await createOrUpdateTest({
                id: recordId,
                tag: tagName,
            });
            // 修复未使用response的问题
            if (response?.data.Tag === 1) {
                message.success('更新成功');
                handleSearch(searchFilters);
                setIsTagNameDrawerVisible(false);
            } else {
                throw new Error('创建或更新测试用例失败');
            }
        } catch (error) { }
    };

    // 处理文本内容中的换行符
    const formatTextWithLineBreaks = (text: string) => {
        // 将 \n 转换为 <br> 标签
        return text.replace(/\n/g, '<br>');
    };

    // 修改打开详细内容的函数
    const openDetailBottomDrawer = (title: string, content: string) => {
        setBottomDrawerTitle(title);
        setBottomDrawerContent(formatTextWithLineBreaks(content || ''));
        setBottomDrawerVisible(true); // 确保这个调用存在
    };

    // 状态显示函数
    const getStatusDisplay = (status: string) => {
        let statusText = status;
        let statusColor = '#52c41a'; // 默认绿色
        let bgColor = '#E3EFDC';
        if (status === 'New create') {
            bgColor = '#E3EFDC';
            statusColor = '#52c41a'; // 绿色
        } else if (status === 'Update') {
            bgColor = '#EAF1FC';
            statusColor = 'var(--oneforma-purple)'; // 蓝色
        } else if (status === 'Delete') {
            bgColor = '#FBE7E5';
            statusColor = '#ff4d4f'; // 红色
        }

        return (
            <div
                style={{
                    backgroundColor: bgColor,
                    height: '15px',
                    lineHeight: '15px',
                    padding: '0 6px',
                    color: statusColor,
                    fontSize: '10px',
                    fontWeight: '500',
                    position: 'absolute',
                    top: '-30px',
                    right: 0,
                }}
            >
                {statusText}
            </div>
        );
    };

    // 获取Breaking Change详情
    const fetchBreakingChangeDetail = async (
        breakingChangeId: string,
        _Id?: string | undefined,
        _MapType?: string | number | null | undefined,
    ) => {
        if (!breakingChangeId) {
            message.error('Breaking Change ID 不能为空');
            return;
        }

        try {
            const response = await getTestCaseByBreakingChangeId({
                breakingChangeId: breakingChangeId,
                testcaseid: _Id,
                type: _MapType,
            });

            if (response.data && response.data.Data) {
                const data = response.data.Data;
                setBreakingChangeData(data.BreakingChange);
            }
        } catch (error) {
            console.error('site获取 Breaking Change 详情失败:', error);
            message.error('获取详情失败，请重试');
        }
    };

    // 返回上一页面
    const goBack = () => {
        navigate(-1);
    }

    // 处理confirm操作
    const handleConfirm = async (record: TestCase) => {
        setSelectedTestCase(record);
        // 获取 Breaking Change 详情
        if (record.BrckingChangeId) {
            await fetchBreakingChangeDetail(
                record.BrckingChangeId,
                record.Id,
                record.MapType,
            );
        }

        // 根据状态弹出不同的模态框
        switch (record.MapType) {
            case 2:
                setIsCreateModalVisible(true);
                break;
            case 0:
                setIsUpdateModalVisible(true);
                break;
            case 1:
                setIsDeleteModalVisible(true);
                break;
            default:
                message.warning('未知的操作类型');
        }
    };

    const updateTestCaseAutomationLocally = (testCaseId: string, isAutomation: number) => {
        setTestCases(prevTestCases =>
            prevTestCases.map(tc =>
                tc.Id === testCaseId
                    ? {
                        ...tc,
                        IsAutomation: isAutomation,
                        // 确保其他字段保持不变
                    }
                    : tc
            )
        );
    };

    // 处理保存草稿
    const handleSaveDraft = async (draftData: any[]) => {
        try {

            const response = await TestCaseSaveDraft(draftData);

            if (response.data) {
                // 只有当 Tag = 1 时才表示成功
                if (response.data.Tag === 1) {
                    message.success('Saved');
                    // 可以选择关闭模态框或执行其他操作
                } else {
                    const errorMessage = response.data.Message || '保存草稿失败';
                    console.error('保存草稿失败:', response.data);
                    message.error(errorMessage);
                }
            } else {
                message.error('保存草稿失败：无响应数据');
            }
        } catch (error) {
            console.error('保存草稿失败:', error);
            message.error('保存草稿失败，请重试');
        }
    };

    // 处理 Apply
    const handleApply = async (applyData: any[]) => {
        try {

            const response = await TestCaseApply(applyData);

            if (response.data) {
                // 只有当 Tag = 1 时才表示成功
                if (response.data.Tag === 1) {
                    message.success('Apply successfully');
                    // 关闭模态框并刷新数据
                    setIsCreateModalVisible(false);
                    setIsUpdateModalVisible(false);
                    setIsDeleteModalVisible(false);
                    refetch();
                } else {
                    const errorMessage = response.data.Message || 'Apply 失败';
                    console.error('Apply 失败:', response.data);
                    message.error(errorMessage);
                }
            } else {
                message.error('Apply 失败：无响应数据');
            }
        } catch (error) {
            console.error('Apply 失败:', error);
            message.error('Apply 失败，请重试');
        }
    };

    const [batchFormValues, setBatchFormValues] = useState({
        libraryIds: [], // 初始值为空数组
    });
    const onConfirmClick = async () => {
        refetch();
    };

    // 定义弹框字段配置
    type FieldConfig = {
        name: string;
        label: string;
        type: 'text' | 'select' | 'selectMultiple';
        placeholder: string;
        rules: { required: boolean; message: string }[];
        options?: any[];
    };

    const createFields: FieldConfig[] = [
        {
            name: 'name',
            label: 'Test Case Suite Name',
            type: 'text',
            placeholder: 'Please enter a category name. eg: xxx Test Cases',
            rules: [{ required: true, message: 'Please enter a category name' }],
        },
        {
            name: 'description',
            label: 'Description',
            type: 'text',
            placeholder: 'Please enter description',
            rules: [{ required: true, message: 'Please enter description' }],
        },
    ];

    // 从 URL 解析分页参数
    const getPaginationFromURL = () => {
        const url = new URL(window.location.href);
        const page = parseInt(url.searchParams.get('page') || '1', 10);
        const pageSize = parseInt(url.searchParams.get('pageSize') || url.searchParams.get('size') || '10', 10);
        setUrlSuiteId(url.searchParams.get('suiteId'))
        return {
            current: page,
            pageSize: pageSize,
            total: 0, // 这个需要从API响应中获取
        };
    };

    // 分页器状态 - 初始值从URL读取
    const [pagination, setPagination] = useState(() => {
        return getPaginationFromURL();
    });


    // 搜索加载状态
    const [searchLoading, setSearchLoading] = useState(false);

    // 获取本地存储的项目信息
    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 主题列表查询
    const suiteList = async () => {
        const projectId = getSelectedProject();
        const envId = sessionStorage.getItem('selectedEnvironmentId');

        let params = {
            pageSize: 1000,
            pageIndex: 1,
            sort: 'Id',
            sortType: 'desc',
            totalCount: 0,
            projectId: projectId,
            name: '',
            summeryinfo: true,
            testCaseIds: '',
            environmentId: envId || '',
        };
        try {
            const response = await getSuiteList(params);
            return response.data;
        } catch (error) {
            console.error('获取主题列表失败:', error);
            return { Data: [] };
        }
    };

    // 使用useQuery管理异步数据
    const { data: suiteData, refetch } = useQuery('suiteList', suiteList);
    const navList = suiteData?.Data || [];

    const suiteOptions = useMemo(() => {
        return navList.map((item: Associate) => ({
            value: item.Id,
            label: item.Name,
        }));
    }, [navList]);

    // 动态生成批量操作表单字段
    const getBatchFormFields = (): FieldConfig[] => {
        return [
            {
                name: 'libraryIds', // 修改为复数形式表示多选
                label: 'Test Case Suite', // 修改label名称
                type: 'selectMultiple',
                placeholder: 'Please select test case suites',
                rules: [
                    {
                        required: true,
                        message: 'Please select at least one test case suite',
                    },
                ], // 必填规则
                options: suiteOptions,
            },
        ];
    };

    const handleBatchAddToSuite = async (values: any) => {
        if (selectedRowKeys.length === 0) {
            message.error('请选择要关联的测试用例');
            return;
        }

        try {
            const res = await addTestCaseToSuiteFromLibrary({
                testCaseIds: selectedRowKeys,
                targetsuiteId: values.libraryIds,
            });

            if (res?.data.Tag !== 1) {
                throw new Error(res.data.message || '添加测试用例失败');
            }

            message.success(
                `已添加 ${selectedRowKeys.length} 个测试用例到选中的套件`,
            );
            setIsBatchModalVisible(false);
        } catch (error: any) {
            message.error(`操作失败: ${error.message || '未知错误'}`);
        }
    };

    // 将activeKey数据映射到SettingsDrawer所需的格式
    const mapActiveKeyToFormValues = (activeKey: SuiteItem): DrawerFormValues => {
        return {
            id: activeKey.Id || '',
            projectId: activeKey.ProjectId || '',
            name: activeKey.Name || '',
            description: activeKey.Description || '',
            role: activeKey.Role || '',
            queueSize: String(activeKey.Maxmum) || '0',
            isBVT: activeKey.IsBVT || false,
            testPhase: activeKey.TestPhase || '',
        };
    };

    // 使用useMemo缓存计算结果，避免不必要的重新计算
    const drawerInitialValues = useMemo(() => {
        if (typeof activeKey === 'object' && activeKey !== null) {
            return mapActiveKeyToFormValues(activeKey);
        }
        return {
            id: '',
            name: '',
            description: '',
            role: '',
            queueSize: '',
            projectId: '',
            testPhase: '',
            isBVT: false,
        };
    }, [activeKey]);


    // 组件挂载时恢复页面状态（从详情页返回时）
    useEffect(() => {
        const savedPageState = localStorage.getItem('sitePageState');
        if (savedPageState && !isDetailPage) {
            try {
                const pageState = JSON.parse(savedPageState);

                // 恢复查询条件
                if (pageState.searchFilters) {
                    setSearchFilters(pageState.searchFilters);
                }

                // 恢复分页状态
                if (pageState.pagination) {
                    setPagination(pageState.pagination);
                }

                // 恢复mapType
                if (pageState.selectedMapType !== undefined) {
                    setSelectedMapType(pageState.selectedMapType);
                }

                // 清除保存的状态，避免下次进入时再次恢复
                localStorage.removeItem('sitePageState');
            } catch (error) {
                console.error('恢复页面状态失败:', error);
            }
        }
    }, [isDetailPage]);

    // 组件挂载时处理URL中的suiteId和showCreateModal参数
    useEffect(() => {
        const suiteId = searchParams.get('suiteId');
        if (suiteId) {
            setUrlSuiteId(suiteId);
        }

        // 检查路由状态中的showCreateModal参数
        const { state } = location;
        if (state && state.showCreateModal) {
            setIsCreateModalOpen(true);
            // 清除路由状态中的参数，避免刷新页面时再次打开
            navigate(`${location.pathname}${location.search}`, { replace: true });
        }
    }, [searchParams, location, navigate]);


    // 修改这个关键的 useEffect，确保在 navList 加载后自动选择并加载数据
    useEffect(() => {
        if (navList && navList.length > 0) {
            let targetSuite: SuiteItem | null = null;

            // 1. 优先使用 URL 中的 suiteId
            if (urlSuiteId) {
                targetSuite =
                    navList.find((item: SuiteItem) => item.Id === urlSuiteId) || null;
            }

            // 2. 如果没有 URL 参数，使用本地存储的 activeThemeId
            if (!targetSuite) {
                const savedThemeId = localStorage.getItem('activeThemeId');
                if (savedThemeId) {
                    targetSuite =
                        navList.find((item: SuiteItem) => item.Id === savedThemeId) || null;
                }
            }

            // 3. 如果还没有，使用第一个项目
            if (!targetSuite && navList.length > 0) {
                targetSuite = navList[0];
            }

            // 设置激活的 suite
            if (targetSuite) {
                // 避免重复设置
                const currentId =
                    typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : '';
                if (currentId !== targetSuite.Id) {
                    setActiveKey(targetSuite);
                    setCurrentSuiteName(targetSuite.Name || 'Test Case Suite');

                    // 设置统计信息
                    const statsInfoData = {
                        Id: '',
                        Count: 0,
                        Pass: 0,
                        Fail: 0,
                        Pending: 0,
                        BaseModifyTime:
                            dayjs().format('MM-DD HH:mm:ss'),
                        Description: '',
                        RunTime: dayjs().format('YYYY-MM-DD'),
                    };

                    setStatsInfo(statsInfoData);
                    // 更新 URL
                    // if (!urlSuiteId || urlSuiteId !== targetSuite.Id) {
                    //     navigate(`?suiteId=${targetSuite.Id}`, { replace: true });
                    // }

                    // 立即触发数据加载
                    //console.log('立即加载测试用例数据，suiteId:', targetSuite.Id);
                    //fetchTestCases(targetSuite.Id);
                }
            }
        }
    }, [navList, urlSuiteId, activeKey, navigate]);

    useEffect(() => {

        let suiteIdToLoad = '';

        if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) {
            suiteIdToLoad = activeKey.Id;
        } else if (urlSuiteId) {
            suiteIdToLoad = urlSuiteId;
        }

        if (suiteIdToLoad) {

            // 延迟 1 秒执行
            const timer = setTimeout(() => {
                fetchTestCases(suiteIdToLoad);
            }, 2000); // 1000ms = 1秒

            // 清理函数
            return () => {
                clearTimeout(timer);
            };
        } else {
            setTestCases([]);
        }
    }, [
        activeKey,
        pagination.current,
        pagination.pageSize,
        searchFilters,
        urlSuiteId,
    ]);

    useEffect(() => {
        const fetchAndSetEnvironmentId = async () => {
            const savedEnvId = sessionStorage.getItem('selectedEnvironmentId');
            const savedEnvName = sessionStorage.getItem('selectedEnvironmentName');
            const projectId = getSelectedProject();

            try {
                const envResponse = await GetListJsonEnvironment({ projectId });
                const envList: { Id: string; EnvironmentName: string; IsDefault: boolean }[] =
                    envResponse?.data?.Data || [];

                if (envList.length === 0) {
                    console.warn('环境列表为空，无法设置 environmentId');
                    setEnvironmentId('');
                    return;
                }

                const matchedEnv = savedEnvId
                    ? envList.find((env) => String(env.Id) === String(savedEnvId))
                    : null;

                const defaultEnv = envList.find((env) => env.IsDefault === true);
                const selectedEnv = matchedEnv || defaultEnv || envList[0];

                const finalEnvId = String(selectedEnv.Id || '');
                const finalEnvName = String(selectedEnv.EnvironmentName || '');

                if (String(finalEnvId) !== String(savedEnvId) || finalEnvName !== (savedEnvName || '')) {
                    sessionStorage.setItem('selectedEnvironmentId', finalEnvId);
                    sessionStorage.setItem('selectedEnvironmentName', finalEnvName);
                }

                setEnvironmentId(finalEnvId);

                const accountResponse = await GetPageListJsonAgentAccountSecret({
                    pageSize: 1000,
                    pageIndex: 1,
                    environmentId: finalEnvId,
                });
                const accountCount = accountResponse?.data?.Total || 0;
                sessionStorage.setItem('accountCount', String(accountCount));
                setAccountCount(accountCount);
            } catch (error) {
                console.error('初始化环境或账号失败:', error);
                message.error('Failed to load environment or account list.');
            }
        };

        fetchAndSetEnvironmentId();
    }, []);
    // 处理分页变化
    const handlePageChange = useCallback((page: number, pageSize: number) => {
        setPagination((prev) => ({ ...prev, current: page, pageSize }));
        // 更新 URL 查询参数，不刷新页面
        const url = new URL(window.location.href);
        url.searchParams.set('page', page.toString());
        url.searchParams.set('pageSize', pageSize.toString());
        window.history.pushState({}, '', url.toString());
    }, []);

    const fetchTestCases = async (suiteId: string) => {
        if (!suiteId) {
            setTestCases([]);
            return;
        }

        setSearchLoading(true);
        let testCaseIds: string[] = [];
        if (stateTestCaseIds.length > 0) {
            testCaseIds = stateTestCaseIds;
        } else {
            const testCaseIdsParam = searchParams.get('testCaseIds') || searchParams.get('caseId');
            if (testCaseIdsParam) {
                try {
                    const parsedIds = JSON.parse(testCaseIdsParam);
                    if (Array.isArray(parsedIds)) {
                        testCaseIds = parsedIds
                            .map((id) => String(id).trim())
                            .filter((id) => id);
                    } else {
                        testCaseIds = testCaseIdsParam.split(',').filter(id => id.trim());
                    }
                } catch {
                    testCaseIds = testCaseIdsParam.split(',').filter(id => id.trim());
                }
            }
        }

        try {
            const queryIsAutomation = Array.isArray(searchFilters.isAutomation)
                ? searchFilters.isAutomation.join(',')
                : (searchFilters.isAutomation || searchParams.get('isAutomation') || '');

            const queryParams = {
                pageSize: pagination.pageSize,
                pageIndex: pagination.current,
                sort: 'Id',
                sortType: 'desc',
                totalCount: 0,
                testCaseIds,
                projectId: "",
                suiteId: '',
                libraryId: searchFilters.libraryId || searchParams.get('libraryId') || '',
                testCaseName: searchFilters.testCaseName || searchParams.get('testCaseName') || '',
                module: searchFilters.module || searchParams.get('module') || '',
                priority: searchFilters.priority || searchParams.get('priority') || '',
                status: searchFilters.status || searchParams.get('status') || '',
                runResult: searchFilters.runResult || '',
                testDateStart: searchFilters.testDateStart || searchParams.get('testDateStart') || '',
                testDateEnd: searchFilters.testDateEnd || searchParams.get('testDateEnd') || '',
                teststep: searchFilters.teststep || searchParams.get('teststep') || '',
                testCaseId: searchFilters.testCaseId || searchParams.get('testCaseId') || '',
                testId: searchFilters.testCaseId || searchParams.get('testId') || '',
                runStatus: [] as string[],
                tag: '',
                isLockQuery: searchFilters.IsLockQuery || false,
                version: '',
                mapType: selectedMapType ? String(selectedMapType) : '',
                environmentId: environmentId,
                optimizeBatchLogId: 0,
                isTestCases: 0,
                isAutomation: queryIsAutomation,
            };

            const backendData = await GetGroupTestCasePageList(queryParams);
            console.log('backendData:', backendData);

            if (backendData.data.Tag === 1) {

                setTestCases(backendData.data.Data);
                const statsInfoData = {
                    // Id: targetSuite.Id || '',
                    Count: backendData.data.Data.length || 0,
                    Pass: backendData.data.SuccessCount || 0,
                    Fail: backendData.data.FailureCount || 0,
                    Pending: 0,
                    BaseModifyTime: dayjs().format('YYYY-MM-DD'),
                    Description: '',
                    RunTime: dayjs().format('YYYY-MM-DD'),
                };
                setStatsInfo(statsInfoData);

                const totalCount = backendData.data.Total || backendData.data.TotalCount || 0;
                setPagination((prev) => ({
                    ...prev,
                    total: totalCount,
                    current: Math.min(prev.current, Math.ceil(totalCount / prev.pageSize)),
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
    };

    // useEffect(() => {
    //     // 添加防抖，避免频繁请求
    //     const timer = setTimeout(() => {
    //         fetchTestCases();
    //     }, 300);

    //     return () => clearTimeout(timer);
    // }, [caseId, suiteId, pagination.current, pagination.pageSize, searchFilters, selectedMapType, environmentId]);


    // 新增：处理运行队列中选中测试用例的强制运行
    const handleForceRunQueue = async () => {
        // if (!activeKey || typeof activeKey !== 'object' || !activeKey.Id) {
        //   message.error('请先选择一个主题');
        //   return;
        // }
        if (selectedQueueRowKeys.length === 0) {
            message.error('请选择要强制运行的测试用例');
            return;
        }
        let effectiveSuiteId =
            typeof activeKey === 'object' && activeKey !== null
                ? activeKey.Id
                : undefined;

        try {
            const res = await createTestCaseRunBatch({
                suiteId: effectiveSuiteId,
                testCaseIds: selectedQueueRowKeys,
                environmentId: environmentId,
                projectId: getSelectedProject(),
            });

            if (res.data && res.data.Tag === 1) {
                message.success(
                    `已强制启动 ${selectedQueueRowKeys.length} 个测试用例运行`,
                );
                // 刷新队列数据
                refetchQueueData();
                setSelectedQueueRowKeys([]); // 清空选中状态
                setSelectedQueueList([]);
            } else {
                message.error(res.data?.Message || '强制运行失败');
            }
        } catch (error: any) {
            message.error(`强制运行失败: ${error.message || '未知错误'}`);
        }
    };

    // 新增：处理主表格中选中测试用例的取消运行
    const handleCancelQueueRun = async () => {
        if (selectedQueueList.length === 0) {
            message.error('请选择要取消的测试用例');
            return;
        }

        // 将选中的Key转换为字符串数组（保持英文逗号分隔）
        const testCaseData = selectedQueueList.map((item) => {
            return {
                testCaseId: item.Id,
                environmentId: item.EnvironmentId
            };
        });
        try {
            // 3. 修改调用方式（直接传递参数对象）
            const res = await cancelRunTestcase(testCaseData);

            if (res.data && res.data.Tag === 1) {
                message.success(
                    `已取消 ${selectedQueueRowKeys.length} 个测试用例的运行`,
                );
                refetchQueueData();
                setSelectedQueueRowKeys([]);
                setSelectedQueueList([]);
                fetchTestCases(typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : urlSuiteId || '');
            } else {
                throw new Error(res.data?.Message || '取消运行失败');
            }
        } catch (error) {
            // message.error(`取消运行失败|| '未知错误'}`);
        }
    };

    // 新增：运行队列表格行选择配置
    const runningQueueRowSelection: RowSelection<RunningQueueItem> = {
        selectedRowKeys: selectedQueueRowKeys,
        onChange: (selectedKeys: Key[], selectedRows: any[]) => {
            setSelectedQueueRowKeys(selectedKeys);
            setSelectedQueueList(selectedRows);
        },
        getCheckboxProps: (record: RunningQueueItem) => ({
            disabled: record.status === 'Finished' || record.status === 'No Run', // 禁止选择已完成和未运行项
        }),
        type: 'checkbox',
    };

    // 获取运行中和总数量的统计
    const getRunningCount = () => {
        return queueData?.Data
            ? queueData.Data.filter((item: QueueItem) => item.RunStatus === 2).length
            : 0;
    };

    const getTotalCount = () => {
        return queueData?.Data.length || 0;
    };

    //  const mapQueueDataToRunningQueue = (data: any[]): RunningQueueItem[] => {
    //   return data.map(item => ({
    //     key: item.Id, // 使用队列项 ID 作为 key
    //     Id: item.Id, // 存储队列项 ID
    //     testCaseId: item.TestId,
    //     suite: item.SuiteName || '-',
    //     testCaseName: item.TestName,
    //     module: item.Module,
    //     status: getStatusText(item.RunStatus),
    //     StartRunTime: item.StartRunTime,
    //     EndRunTime: item.EndRunTime,
    //     runLogId: item.Id,
    //     batchRunId: item.Id
    //   }));
    // };

    // 处理搜索
    const handleSearch = (values: any) => {
        const formattedParams = {
            ...values,
            testDateStart: values.testDate?.[0]?.format('YYYY-MM-DD') || '',
            testDateEnd: values.testDate?.[1]?.format('YYYY-MM-DD') || '',
        };

        delete formattedParams.testDate;

        // 更新搜索参数状态（包括重置runResult），但保留 IsLockQuery
        setSearchFilters((prev) => ({
            ...formattedParams,
            runResult: '',
            ...(prev.IsLockQuery && { IsLockQuery: true }),
        }));

        setPagination((prev) => ({ ...prev, current: 1 }));
    };

    // 处理Locked Script Cases搜索
    const handleLockedSearch = (isLocked: boolean) => {

        // 更新搜索参数状态，只有为true时才设置IsLockQuery
        setSearchFilters((prevFilters) => {
            const newFilters = { ...prevFilters };
            if (isLocked) {
                newFilters.IsLockQuery = true;
            } else {
                delete newFilters.IsLockQuery;
            }
            return newFilters;
        });

        // 重置到第一页
        setPagination((prev) => ({ ...prev, current: 1 }));
    };

    // 重置搜索条件
    const handleReset = () => {
        console.log('执行重置');

        // 重置搜索参数状态
        setSearchFilters({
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
            isAutomation: [],
            // 不包含 IsLockQuery，因为重置时不应该传递该参数
        });

        // 重置到第一页
        setPagination({
            current: 1,
            pageSize: 10,
            total: pagination.total, // 保持总数不变
        });
    };

    // 处理导航到详情页
    // const handleNavigateToDetail = (testCaseId: string, e?: React.MouseEvent) => {
    //     if (e) {
    //         e.preventDefault();
    //     }

    //     // 保存当前选中的Theme ID到localStorage
    //     let currentSuiteId = '';
    //     if (activeKey && typeof activeKey === 'object' && activeKey.Id) {
    //         currentSuiteId = activeKey.Id;
    //         localStorage.setItem('activeThemeId', currentSuiteId);
    //         console.log('保存activeThemeId到localStorage:', currentSuiteId);
    //     }

    //     // 保存当前的查询条件和分页状态到localStorage
    //     const pageState = {
    //         searchFilters,
    //         pagination: {
    //             current: pagination.current,
    //             pageSize: pagination.pageSize,
    //             total: pagination.total,
    //         },
    //         selectedMapType, // 保存选中的mapType
    //         suiteId: currentSuiteId,
    //     };
    //     localStorage.setItem('sitePageState', JSON.stringify(pageState));
    //     console.log('保存页面状态:', pageState);

    //     // 导航到详情页，并在 URL 中保留 suiteId
    //     navigate(
    //         `/suite/Detail/${testCaseId}${currentSuiteId ? `?suiteId=${currentSuiteId}` : ''}`,
    //     );
    // };

    // 表格行选择配置
    const rowSelection: RowSelection<TestCase> = {
        selectedRowKeys,
        onChange: (selectedRowKeys: Key[], selectedRows: TestCase[]) => {
            console.log('选中行:', selectedRowKeys, selectedRows);
            setSelectedRowKeys(selectedRowKeys);
        },
        onSelect: (record, selected) => {
            console.log('选中行变化:', selected, record);
        },
        // 添加行点击选择功能
        type: 'checkbox',
        // 点击行时自动选中
    };

    const handleRowClick = (record: TestCase) => ({
        onClick: (e: React.MouseEvent) => {
            // 检查点击的元素是否是Automation下拉菜单相关的元素
            const target = e.target as HTMLElement;
            const isAutomationClick =
                target.closest('.ant-dropdown-trigger') ||
                target.closest('.ant-dropdown') ||
                target.closest('.ant-dropdown-menu');

            // 如果是点击Automation下拉菜单，不触发行选择
            if (isAutomationClick) {
                return;
            }

            const key = record.Id;
            setSelectedRowKeys((prevKeys) => {
                if (prevKeys.includes(key)) {
                    return prevKeys.filter((k) => k !== key);
                } else {
                    return [...prevKeys, key];
                }
            });
        },
    });

    const getBatchDetail = async (BatchDetailId: string) => {
        const { data } = await getTestCaseRunBatchDetailList({
            TestCaseId: BatchDetailId,
            environmentId: environmentId,
        });
        if (data?.Data.StepsDetail) {
            setStatusData(data.Data.StepsDetail);
        } else {
            setStatusData([]); // 重置为空数组或保持原状
        }
        setIsStatusOpen(true);
    };

    // const openNewWindow = (content: string, title: string) => {
    //   // 对内容进行编码处理
    //   const encodedContent = encodeURIComponent(content);
    //   const encodedTitle = encodeURIComponent(title);

    //   // 构建查询参数字符串
    //   const params = new URLSearchParams({
    //     content: encodedContent,
    //     title: encodedTitle
    //   });

    //   const url = `/suite/TableDetail?${params.toString()}`; // 示例URL，实际使用时替换为你的页面URL
    //   const windowName = 'newWindow';
    //   const windowFeatures = [
    //     'width=800',
    //     'height=600',
    //     'resizable=yes',
    //     'scrollbars=yes',
    //     'location=yes',
    //     'menubar=no',
    //     'toolbar=no'ƒ
    //   ].join(',');

    //   // 打开新窗口
    //   const newWindow = window.open(url, windowName, windowFeatures);

    //   // 检查是否成功打开（处理浏览器阻止弹出的情况）
    //   if (!newWindow) {
    //     alert('浏览器阻止了弹出窗口。请允许此网站的弹出窗口以查看演示。');
    //   }
    // };

    // 解锁
    // const handleLockUnlockScript = async (testCaseId: string, isLocked: boolean) => {
    //   try {
    //     let res;
    //     if (isLocked) {
    //       // 解锁操作
    //       res = await unLock({ testCaseId: testCaseId });
    //       message.success('解锁成功');
    //     } else {
    //       // 锁定操作
    //       res = await lockTestCaseQuery({ testCaseId: testCaseId });
    //       message.success('锁定成功');
    //     }

    //     if (res.data && res.data.Tag !== 1) {
    //       message.error(res.data?.Message || (isLocked ? '解锁失败' : '锁定失败'));
    //       return;
    //     }

    //     // 刷新当前测试用例数据
    //     if (activeKey && (typeof activeKey === 'object' && 'Id' in activeKey)) {
    //       fetchTestCases(activeKey.Id);
    //     } else if (urlSuiteId) {
    //       fetchTestCases(urlSuiteId);
    //     }
    //   } catch (error: any) {
    //     message.error(`操作失败: ${error.message || '未知错误'}`);
    //   }
    // };

    //获取library列表
    const { data: libraryData } = useQuery('libraryList', () => {
        const projectString = localStorage.getItem('selectedProject');
        const selectedProject = projectString ? JSON.parse(projectString) : null;

        return getLibraryGet({
            pageSize: 100,
            pageIndex: 1,
            sort: 'id',
            sortType: 'desc',
            totalCount: 0,
            projectId: selectedProject,
            name: '',
            summeryinfo: true,
        }).then((res) => res.data);
    });

    // const CaseSetting = async (item: TestCase) => {
    //   const res = await getAccount({ libraryId: item.LibraryId });
    //   let data = res.data.Data;
    //   setNoEditInitialValues({
    //     id: data.Id || '',
    //     name: data?.AccountName || '',
    //     projectId: item.Id || '',
    //     url: data?.URL || '',
    //     role: data?.Role || '',
    //     sitemap: data?.SiteMap || '',
    //     accountName: data?.AccountName || '',
    //     password: data?.Password || '',
    //     libraryId: item.LibraryId || '',
    //   });
    //   setNoEditDrawerVisible(true);
    // }

    const getRowClassName = (record: TestCase) => {
        // 根据 MapType 设置背景色
        if (record.NewCreate === 0) { // New create
            return 'new-create-row';
        }
        return '';
    };

    // 表格列配置
    const columns = [
        {
            title: 'Test Case ID',
            dataIndex: 'TestId',
            key: 'TestId',
            width: 150,
            sorter: (a: TestCase, b: TestCase) => a.TestId.localeCompare(b.TestId),
            render: (TestId: string, record: TestCase) => {
                // 1. 获取当前 suiteId（根据你的逻辑调整）
                const currentSuiteId =
                    (typeof activeKey === 'object' && activeKey?.Id) ||
                    urlSuiteId ||
                    '';

                // 2. 构建 URL 查询参数（关键！把所有上下文放进 URL）
                const params = new URLSearchParams();
                params.set('suiteId', currentSuiteId);

                if (pagination.current > 1) {
                    params.set('page', pagination.current.toString());
                }
                if (searchFilters.testCaseName) {
                    params.set('testCaseName', searchFilters.testCaseName);
                }
                if (selectedMapType !== undefined) {
                    params.set('mapType', selectedMapType.toString());
                }

                // 3. 生成完整 URL
                const url = `/suite/Detail/${record.Id}?${params.toString()}`;

                // 4. 渲染链接
                return (
                    <a
                        href={url}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => {
                            // 如果是普通点击（不是 Ctrl/Cmd + 点击），走 SPA 跳转
                            if (!e.ctrlKey && !e.metaKey) {
                                e.preventDefault();
                                navigate(url); // 使用 React Router 的 navigate
                            }
                            // 如果是 Ctrl/Cmd + 点击 或 右键新标签页打开，走原生 href（已包含完整参数）
                        }}
                        style={{ color: 'var(--oneforma-purple)', textDecoration: 'underline', cursor: 'pointer' }}
                    >
                        {TestId}
                    </a>
                );
            }
        },
        {
            title: 'Test Case Name',
            dataIndex: 'TestName',
            key: 'TestName',
            width: 200,
            sorter: (a: TestCase, b: TestCase) => a.TestName.localeCompare(b.TestName),
            render: (text: string) => (
                <div className={styles.truncatedContent}>{text}</div>
            ),
        },
        {
            title: 'Tag',
            dataIndex: 'Tag',
            key: 'Tag',
            width: 150,
            render: (text: string, record: TestCase) => (
                <div>
                    <div
                        style={{
                            minHeight: '32px',
                            lineHeight: '20px',
                            background: '#F4F4F4',
                            width: '100px',
                            padding: '0 8px',
                            borderRadius: '13px',
                            color: text ? '#000' : ' #989898',
                            cursor: record.IsLockQuery ? 'pointer' : 'not-allowed',
                            fontSize: '12px',
                            display: 'flex',
                            alignItems: 'center',
                            opacity: record.IsLockQuery ? 1 : 0.5,
                        }}
                        onClick={(e) => record.IsLockQuery && openDrawer(record, e)}
                    >
                        <img
                            src={setting}
                            alt=""
                            width="13"
                            height="13"
                            style={{ marginRight: '5px' }}
                        />
                        {text || 'Add tag'}
                    </div>
                </div>
            ),
        },
        {
            title: 'Status',
            dataIndex: 'RunStatus',
            key: 'RunStatus',
            width: 130,
            sorter: (a: TestCase, b: TestCase) => parseInt(a.RunStatus, 10) - parseInt(b.RunStatus, 10),
            render: (status: string) => {
                const numericStatus = parseInt(status, 10);
                if (numericStatus === 0) {
                    return (
                        <div className="statusName">
                            <div className="line"></div>
                            <div className="font">No Run</div>
                        </div>
                    );
                } else if (numericStatus === 1) {
                    return (
                        <div className="statusName">
                            <div className="line startbg"></div>
                            <div className="font start">No Start</div>
                        </div>
                    );
                } else if (numericStatus === 2) {
                    return (
                        <div className="statusName">
                            <div className="line runningbg"></div>
                            <div className="font running">Running</div>
                        </div>
                    );
                } else if (numericStatus === 3) {
                    return (
                        <div className="statusName">
                            <div className="line finishbg"></div>
                            <div className="font finish">Finished</div>{' '}
                        </div>
                    );
                } else if (numericStatus === 4) {
                    return (
                        <div className="statusName">
                            <div className="line startbg"></div>
                            <div className="font start">Deferred</div>
                        </div>
                    );
                }
            },
        },
        {
            title: 'Run result',
            dataIndex: 'RunResult',
            key: 'RunResult',
            width: 240,
            sorter: (a: TestCase, b: TestCase) => parseInt(a.RunResult, 10) - parseInt(b.RunResult, 10),
            render: (status: string, record: any) => {
                const handleClick = () => {
                    getBatchDetail(record.Id);
                };
                const statusNum = parseInt(status, 10);
                if (statusNum === 0) {
                    return (
                        <span className="pending" onClick={handleClick}>
                            {' '}
                            Pending
                        </span>
                    );
                } else if (statusNum === 1) {
                    return (
                        <span className="pass" onClick={handleClick}>
                            Pass
                        </span>
                    );
                } else if (statusNum === 2) {
                    // Blocked: upstream dependency failed; Fail: own failure
                    const isBlocked = record.PostResult && record.PostResult.includes('上游依赖');
                    // Translate Chinese PostResult to English for tooltip
                    const tooltipText = record.PostResult
                        ? record.PostResult.replace(/上游依赖/g, 'Upstream dependency').replace(/执行失败，无法获取输入变量/g, 'execution failed, unable to get input variables')
                        : '';
                    return (
                        <span className={isBlocked ? 'blocked' : 'fail'} onClick={handleClick} title={tooltipText || ''}>
                            {isBlocked ? 'Blocked' : 'Fail'}
                        </span>
                    );
                } else if (statusNum === 3) {
                    return (
                        <span className="cancelled" onClick={handleClick}>
                            Cancelled
                        </span>
                    );
                }
            },
        },
        {
            // P5-UiDrift: per-case UI-drift verdict stamped by the precheck.
            // changed = the case references labels renamed/removed in the live
            // app (FE source is stale) — the failure is not a case defect.
            // Versioned triage (spec: versioned-baseline-drift-triage): legacy
            // "drifted"/"clean" are mapped on read; the tooltip shows the
            // verdict baseline version + matched detail.
            title: 'UI Drift',
            dataIndex: 'UiDriftStatus',
            key: 'UiDriftStatus',
            width: 110,
            filters: [
                { text: 'Changed', value: 'changed' },
                { text: 'Unchanged', value: 'unchanged' },
                { text: 'Not Checked', value: 'not_checked' },
            ],
            onFilter: (value: React.Key | boolean, record: TestCase) => {
                const raw = (record.UiDriftStatus || 'not_checked').toLowerCase();
                const status = raw === 'drifted' ? 'changed' : raw === 'clean' ? 'unchanged' : raw;
                return status === value;
            },
            render: (_: string, record: TestCase) => {
                const raw = (record.UiDriftStatus || 'not_checked').toLowerCase();
                const status = raw === 'drifted' ? 'changed' : raw === 'clean' ? 'unchanged' : raw;
                const version = record.DriftBaselineVersion || '';
                if (status === 'changed') {
                    return (
                        <Tooltip
                            title={
                                <div>
                                    <div>Drift verdict version: {version || 'N/A'}</div>
                                    <div style={{ maxWidth: 320, whiteSpace: 'pre-wrap', marginTop: 4 }}>
                                        {record.UiDriftDetail ||
                                            'Case steps reference labels renamed/removed in the live UI (FE source is stale).'}
                                    </div>
                                </div>
                            }
                        >
                            <Tag color="gold">Changed</Tag>
                        </Tooltip>
                    );
                }
                if (status === 'unchanged') {
                    return (
                        <Tooltip title={`Drift verdict version: ${version || 'N/A'}`}>
                            <Tag color="green">Unchanged</Tag>
                        </Tooltip>
                    );
                }
                return <Tag>Not Checked</Tag>;
            },
        },
        {
            title: 'Test Steps',
            dataIndex: 'TestCaseDetail',
            key: 'TestCaseDetail',
            width: 400,
            render: (html: string, record: TestCase) => {
                return (
                    <div style={{ position: 'relative' }}>
                        <div
                            className={styles.truncatedContent}
                            style={{ marginRight: 24 }}
                            dangerouslySetInnerHTML={{ __html: html || '' }}
                        />
                        <Button
                            type="link"
                            className="moreBtn"
                            icon={
                                <EllipsisOutlined
                                    style={{ fontSize: '28px', fontWeight: 'bold' }}
                                />
                            }
                            // style={{  background:'#ccc'}}
                            onClick={() =>
                                openDetailBottomDrawer(
                                    `Test Steps - ${record.TestName}`,
                                    record.TestCaseDetail,
                                )
                            }
                        // onClick={() => openDetailAccordion(`Test Steps - ${record.TestName}`, record.TestCaseDetail)}
                        />
                    </div>
                );
            },
        },
        // {
        //     title: 'Expected Results',
        //     dataIndex: 'ExpectedResult',
        //     key: 'ExpectedResult',
        //     width: 400,
        //     render: (html: string, record: TestCase) => {
        //         return (
        //             <div style={{ position: 'relative' }}>
        //                 <div
        //                     className={styles.truncatedContent}
        //                     style={{ marginRight: 24 }}
        //                     dangerouslySetInnerHTML={{ __html: html || '' }}
        //                 />
        //                 <Button
        //                     type="link"
        //                     className="moreBtn"
        //                     icon={
        //                         <EllipsisOutlined
        //                             style={{ fontSize: '28px', fontWeight: 'bold' }}
        //                         />
        //                     }
        //                     onClick={() =>
        //                         openDetailBottomDrawer(
        //                             `Expected Results - ${record.TestName}`,
        //                             record.ExpectedResult,
        //                         )
        //                     }
        //                 ></Button>
        //             </div>
        //         );
        //     },
        // },
        // {
        //     title: 'Actual Results',
        //     dataIndex: 'ActualResult',
        //     key: 'ActualResult',
        //     width: 200,
        //     render: (html: string, record: TestCase) => {
        //         return (
        //             <div style={{ position: 'relative' }}>
        //                 <div
        //                     className={styles.truncatedContent}
        //                     style={{ marginRight: 24 }}
        //                     dangerouslySetInnerHTML={{ __html: html || '' }}
        //                 />
        //                 <Button
        //                     type="link"
        //                     className="moreBtn"
        //                     icon={
        //                         <EllipsisOutlined
        //                             style={{ fontSize: '28px', fontWeight: 'bold' }}
        //                         />
        //                     }
        //                     onClick={() =>
        //                         openDetailBottomDrawer(
        //                             `Actual Results - ${record.TestName}`,
        //                             record.ActualResult,
        //                         )
        //                     }
        //                 ></Button>
        //             </div>
        //         );
        //     },
        // },
        {
            title: 'Role',
            dataIndex: 'Role',
            key: 'Role',
            width: 200,
            // render: (html: string, record: TestCase) => {
            //   // return (
            //   //   <div style={{ position: 'relative' }}>
            //   //     <div
            //   //       className={styles.truncatedContent}
            //   //       style={{ marginRight: 24 }}
            //   //       dangerouslySetInnerHTML={{ __html: html || '' }}
            //   //     />
            //   //     <Button
            //   //       type="link"
            //   //       className='moreBtn'
            //   //       icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
            //   //       onClick={() => openDetailBottomDrawer(`Actual Results - ${record.TestName}`, record.ActualResult)}
            //   //     >
            //   //     </Button>
            //   //   </div>
            //   // );
            // },
        },
        {
            title: 'Test Phase',
            dataIndex: 'TestPhase',
            key: 'TestPhase',
            width: 180,
            render: (testPhase: string, record: TestCase) => {
                // 测试阶段选项配置
                const testPhaseOptions = [
                    { value: 'Unit Testing', label: 'Unit Testing', color: '#5ED895' },
                    {
                        value: 'Integration Testing',
                        label: 'Integration Testing',
                        color: '#F7CD5A',
                    },
                    {
                        value: 'System Testing',
                        label: 'System Testing',
                        color: '#B5D15F',
                    },
                    {
                        value: 'Acceptance Testing',
                        label: 'Acceptance Testing',
                        color: '#5CC4ED',
                    },
                ];

                // 安全处理testPhase值
                const safeTestPhase = testPhase || '';

                // 将字符串转换为数组
                const testPhaseArray = safeTestPhase
                    ? safeTestPhase.split(', ').filter((phase) => phase.trim())
                    : [];

                // 检查是否有未知的测试阶段值
                const knownValues = testPhaseOptions.map((option) => option.value);
                const unknownValues = testPhaseArray.filter(
                    (phase) => !knownValues.includes(phase),
                );

                // 如果有未知值，添加到选项中
                unknownValues.forEach((unknownValue) => {
                    if (
                        !testPhaseOptions.find((option) => option.value === unknownValue)
                    ) {
                        testPhaseOptions.push({
                            value: unknownValue,
                            label: unknownValue,
                            color: 'default',
                        });
                    }
                });

                return (
                    <Select
                        mode="multiple"
                        value={testPhaseArray}
                        placeholder="Select Test Phase"
                        style={{ width: '100%' }}
                        allowClear
                        onChange={async (values: string[]) => {
                            // 将数组转换为逗号分隔的字符串
                            const stringValue = values.join(', ');

                            try {
                                const updateData = {
                                    id: record.Id,
                                    suiteId: typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : urlSuiteId || '',
                                    testId: record.TestId,
                                    testName: record.TestName,
                                    module: record.Module || '',
                                    priority: record.Priority || 0,
                                    status: record.Status || '',
                                    expectedResult: record.ExpectedResult || '',
                                    actualResult: record.ActualResult || '',
                                    postResult: record.PostResult || '',
                                    testCaseDetail: record.TestCaseDetail || '',
                                    tag: record.Tag || '',
                                    testPhase: stringValue,
                                    type: record.MapType?.toString() || '',
                                    preconditions: record.Preconditions || '',
                                    role: record.Role || '',
                                    libraryId: record.LibraryId || '',
                                    breakingId: record.BrckingChangeId || '',
                                    requestresolution: record.RequestResolution || '',
                                    isAutomation: record.IsAutomation || 0
                                };
                                const response = await createOrUpdateTest(updateData);

                                if (response?.data?.Tag === 1) {
                                    message.success('测试阶段更新成功');
                                    handleSearch({});
                                } else {
                                    message.error('测试阶段更新失败');
                                }
                            } catch (error) {
                                console.error('更新测试阶段失败:', error);
                                message.error('更新测试阶段失败');
                            }
                        }}
                    >
                        {testPhaseOptions.map((option) => (
                            <Select.Option key={option.value} value={option.value}>
                                <Tag color={option.color}>{option.label}</Tag>
                            </Select.Option>
                        ))}
                    </Select>
                );
            },
        },
        {
            title: 'Module',
            dataIndex: 'Module',
            key: 'Module',
            width: 120,
            sorter: (a: TestCase, b: TestCase) => a.Module.localeCompare(b.Module),
            render: (text: string) => (
                <div className={styles.truncatedContent}>{text}</div>
            ),
        },
        {
            title: 'Priority',
            dataIndex: 'Priority',
            key: 'Priority',
            width: 100,
            // sorter: (a: TestCase, b: TestCase) => parseInt(a.Priority, 10) - parseInt(b.Priority, 10),
            render: (status: string) => {
                const numericStatus = parseInt(status, 10);
                if (numericStatus === 1) {
                    return <span> High</span>;
                } else if (numericStatus === 2) {
                    return <span>Medium</span>;
                } else if (numericStatus === 3) {
                    return <span>Low</span>;
                }
            },
        },
        // {
        //     title: 'Preconditions',
        //     dataIndex: 'Preconditions',
        //     key: 'Preconditions',
        //     width: 200,
        //     render: (text: string) => <span>{text || '-'}</span>,
        // },

        {
            title: 'Test Date',
            dataIndex: 'StartRunTime',
            key: 'StartRunTime',
            width: 200,
            sorter: (a: TestCase, b: TestCase) => {
                if (!a.StartRunTime || a.StartRunTime.startsWith('1970-')) return 1;
                if (!b.StartRunTime || b.StartRunTime.startsWith('1970-')) return -1;
                return new Date(a.StartRunTime).getTime() - new Date(b.StartRunTime).getTime();
            },
            render: (text: string) => {
                // 检查是否是1970年开头的无效日期
                if (!text || text.startsWith('1970-01-01')) {
                    return <span>-</span>;
                }
                try {
                    const formattedDate = dayjs(text).format("YYYY-MM-DD HH:mm:ss");
                    // 额外检查格式化后的日期是否还包含1970
                    if (formattedDate.startsWith('1970-')) {
                        return <span>-</span>;
                    }
                    return <span>{formattedDate}</span>;
                } catch (error) {
                    return <span>-</span>;
                }
            },
        },
        {
            title: 'Operation',
            key: 'action',
            fixed: 'right' as const,
            width: 410,
            render: (_: unknown, record: TestCase) => {
                // 获取当前automation状态的显示文本
                const currentAutomationText = record.IsAutomation === 1 ? 'Automation' : record.IsAutomation === 2 ? 'Partial-automation' : 'Manual';

                // 创建Automation下拉菜单
                const automationMenu = (
                    <Menu
                        onClick={async ({ key, domEvent }) => {
                            domEvent.stopPropagation();
                            const newIsAutomationValue = parseInt(key);

                            try {
                                // 1. 先乐观地更新本地状态，UI 会立刻变化
                                updateTestCaseAutomationLocally(record.Id, newIsAutomationValue);

                                // 2. 再调用 API 同步到后端
                                const updateData = {
                                    id: record.Id,
                                    suiteId: typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : urlSuiteId || '',
                                    testId: record.TestId,
                                    testName: record.TestName,
                                    module: record.Module || '',
                                    priority: record.Priority || 0,
                                    status: record.Status || '',
                                    expectedResult: record.ExpectedResult || '',
                                    actualResult: record.ActualResult || '',
                                    postResult: record.PostResult || '',
                                    testCaseDetail: record.TestCaseDetail || '',
                                    tag: record.Tag || '',
                                    testPhase: record.TestPhase || '',
                                    type: record.MapType?.toString() || '',
                                    preconditions: record.Preconditions || '',
                                    role: record.Role || '',
                                    libraryId: record.LibraryId || '',
                                    breakingId: record.BrckingChangeId || '',
                                    requestresolution: record.RequestResolution || '',
                                    isAutomation: newIsAutomationValue
                                };

                                const response = await createOrUpdateTest(updateData);

                                if (response?.data?.Tag === 1) {
                                    message.success(`successfully updated`);
                                    // 注意：这里不再需要 handleSearch 或 refetch，因为本地状态已经更新了
                                } else {
                                    // 如果 API 调用失败，需要回滚本地状态
                                    updateTestCaseAutomationLocally(record.Id, record.IsAutomation!);
                                    message.error(response.data?.Message || 'Failed to update automation type');
                                }
                            } catch (error) {
                                // 如果 API 调用失败，需要回滚本地状态
                                updateTestCaseAutomationLocally(record.Id, record.IsAutomation!);
                                message.error('Failed to update automation type');
                            }
                        }}
                    >
                        <Menu.Item key="1">
                            <div
                                style={{
                                    color: '#000',
                                    fontWeight: (record.IsAutomation === 1) ? 'bold' : 'normal',
                                }}
                            >
                                Automation
                            </div>
                        </Menu.Item>
                        <Menu.Item key="0">
                            <div
                                style={{
                                    color: '#000',
                                    fontWeight: (record.IsAutomation === 0) ? 'bold' : 'normal',
                                }}
                            >
                                Manual
                            </div>
                        </Menu.Item>
                        <Menu.Item key="2">
                            <div
                                style={{
                                    color: '#000',
                                    fontWeight: (record.IsAutomation === 2) ? 'bold' : 'normal', // 修改这里：应该是2
                                }}
                            >
                                Partial-automation
                            </div>
                        </Menu.Item>
                    </Menu>
                );

                // 判断是否为Manual状态（IsAutomation === 0）
                const isManual = record.IsAutomation === 0;

                return (
                    <div style={{ position: 'relative' }}>
                        {/* 状态显示 */}
                        {record.MapType === 2 && getStatusDisplay('New create')}
                        {record.MapType === 0 && getStatusDisplay('Update')}
                        {record.MapType === 1 && getStatusDisplay('Delete')}

                        {/* 操作按钮 */}
                        <div>
                            {/* 根据isManual状态决定是否禁用Run按钮 */}
                            {isManual ? (
                                <Tooltip title="Manual状态不能执行Run操作">
                                    <span style={{ color: '#ccc', cursor: 'not-allowed' }}>
                                        <CaretRightOutlined style={{ fontSize: 18 }} /> Run
                                    </span>
                                </Tooltip>
                            ) : (
                                <a
                                    href="#"
                                    onClick={(e) => {
                                        e.preventDefault();
                                        e.stopPropagation(); // 阻止事件冒泡
                                        handleRunSingle(record.Id);
                                    }}
                                >
                                    <CaretRightOutlined style={{ fontSize: 18 }} /> Run
                                </a>
                            )}

                            <span style={{ margin: '0 10px' }}>|</span>

                            <a
                                href="#"
                                onClick={(e) => {
                                    e.preventDefault();
                                    e.stopPropagation(); // 阻止事件冒泡
                                    handleLockScript(record.Id, Boolean(record.IsLockQuery));
                                }}
                            >
                                {record.IsLockQuery ? (
                                    <span className="lock">
                                        <span className="lock-icon"></span>
                                        Lock Script
                                    </span>
                                ) : (
                                    <Tooltip title="If lock, it will not generate new scripts in the next run.">
                                        <span className="unlock">
                                            <span className="unlock-icon"></span>
                                            Lock Script
                                        </span>
                                    </Tooltip>
                                )}
                            </a>

                            {/* 修改：根据状态显示不同背景色 */}
                            <span style={{ margin: '0 10px' }}>|</span>
                            <Dropdown
                                overlay={automationMenu}
                                trigger={['click']}
                                overlayClassName="automation-dropdown"
                            >
                                <a
                                    href="#"
                                    onClick={(e) => {
                                        e.preventDefault();
                                        e.stopPropagation(); // 阻止事件冒泡
                                    }}
                                    className="automation-dropdown-trigger"
                                    style={{
                                        background: record.IsAutomation === 1 ? '#D8FFE9' : record.IsAutomation === 2 ? '#FFE4B5' : '#FFFBD8', // 为Partial-automation添加不同背景色
                                        color: '#2F3133',
                                        padding: '5px',
                                        fontWeight: 'normal'
                                    }}
                                >
                                    {currentAutomationText} <DownOutlined />
                                </a>
                            </Dropdown>

                            <span style={{ margin: '0 10px' }}>|</span>
                            {record.BrckingChangeId && (
                                <span
                                    style={{ color: '#006BD3', cursor: 'pointer' }}
                                    onClick={(e) => {
                                        e.stopPropagation(); // 阻止事件冒泡
                                        handleConfirm(record);
                                    }}
                                >
                                    <RightSquareOutlined style={{ marginRight: 8 }} />
                                    confirm
                                </span>
                            )}
                            {record.AccountId === '0' && (
                                <ExclamationCircleOutlined
                                    style={{ color: 'red', position: 'absolute', top: 35 }}
                                />
                            )}
                            {/* Spec: restore-llm-fallback-with-throttling-and-incremental-harness
                                Task 6 SubTask 6.1 — failed-case row icons.
                                Only render when RunResult === 2 (Fail). Two icon buttons:
                                - "Diagnostic Report" (BugOutlined) → opens modal with
                                  WhatFailed/WhyItFailed/QuickFix + "Rerun this case" button.
                                - "Harness This Case" (ToolOutlined) → triggers single-case
                                  harness run (POST /api/Harness/RunCase). */}
                            {parseInt(record.RunResult, 10) === 2 && (
                                <>
                                    <span style={{ margin: '0 10px' }}>|</span>
                                    <Tooltip title="Diagnostic Report: View why this case failed and how to fix it">
                                        <span
                                            style={{ color: '#ff4d4f', cursor: 'pointer' }}
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                handleDiagnosticReportClick(record);
                                            }}
                                        >
                                            <BugOutlined style={{ marginRight: 4 }} />
                                            Diagnostic Report
                                        </span>
                                    </Tooltip>
                                    <span style={{ margin: '0 10px' }}>|</span>
                                    <Tooltip title="Harness This Case: Re-run standardize + resolver for this single case">
                                        <span
                                            style={{ color: '#0958d9', cursor: 'pointer' }}
                                            onClick={(e) => {
                                                e.stopPropagation();
                                                handleHarnessThisCaseClick(record);
                                            }}
                                        >
                                            <ToolOutlined style={{ marginRight: 4 }} />
                                            Harness This Case
                                        </span>
                                    </Tooltip>
                                </>
                            )}
                        </div>
                    </div>
                );
            }
        }
    ];

    // 运行单个测试用例
    // if (!activeKey || typeof activeKey !== 'object' || !activeKey.Id) {
    //   message.error('请选择一个主题');
    //   return;
    // }
    const handleRunSingle = async (testCaseId: string) => {
        try {
            const currentSuiteId = typeof activeKey === 'object' && activeKey?.Id
                ? activeKey.Id
                : urlSuiteId || '';
            const res = await createTestCaseRun({
                TestCaseId: testCaseId,
                environmentId: environmentId,
                suiteId: currentSuiteId,
            });

            if (res.data && res.data.Tag === 1) {
                message.success('测试用例已启动运行');
            } else {
                message.error(res.data?.Message || '启动测试失败');
            }
        } catch (error: any) {
            message.error(`启动测试失败: ${error.message || '未知错误'}`);
        }
    };

    // 锁定运行测试用例(单个)
    const handleLockScript = async (testCaseId: string, _isLocked: boolean) => {

        try {
            const suiteId =
                activeKey && typeof activeKey === 'object' && 'Id' in activeKey
                    ? String(activeKey.Id)
                    : urlSuiteId || '';
            if (!suiteId) {
                message.error('suiteId is required');
                return;
            }
            // 根据当前状态决定执行锁定还是解锁操作
            const { data } = await (_isLocked
                ? unLock({ testCaseId: testCaseId, environmentId: environmentId, suiteId })
                : lockTestCaseQuery({
                    testCaseId: testCaseId,
                    environmentId: environmentId,
                    suiteId,
                }));

            // 统一处理API响应
            if (data?.Tag !== 1) {
                throw new Error(data?.Message || '操作失败');
            }

            // 成功提示（区分批量操作和单操作）
            if (_isLocked && selectedRowKeys.length > 1) {
                message.success(`已解锁 ${selectedRowKeys.length} 个测试用例`);
            } else {
                message.success(_isLocked ? '解锁成功' : '锁定成功');
            }

            await refreshTestCaseList();

            if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) {
                // fetchTestCases(activeKey.Id); // 使用当前主题ID刷新
            } else if (urlSuiteId) {
                fetchTestCases(urlSuiteId); // 使用URL中的suiteId刷新
            } else {
                refetch(); // 刷新主题列表（React Query方式）
            }
        } catch (error: any) {
            // 统一错误处理
            message.error(`操作失败: ${error.message || '未知错误'}`);
        }
    };

    const refreshTestCaseList = async () => {
        let suiteIdToLoad = '';

        if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) {
            suiteIdToLoad = activeKey.Id;
        } else if (urlSuiteId) {
            suiteIdToLoad = urlSuiteId;
        }

        if (suiteIdToLoad) {
            await fetchTestCases(suiteIdToLoad);
        } else {
            console.log('没有有效的 suiteId，无法刷新数据');
        }
    };

    // 锁定运行测试用例(多个)
    const handleLockScripts = async () => {
        if (selectedRowKeys.length > 1) {
            message.error('只能选择一条数据');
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
            const res = await lockTestCaseQuery({
                environmentId: environmentId,
                testCaseId: selectedRowKeys[0],
                suiteId,
            });

            if (res.data && res.data.Tag !== 1) {
                message.error(res.data?.Message || '锁定测试失败');
                return;
            }
            message.success(`已锁定 ${selectedRowKeys.length} 个测试用例`);
        } catch (error: any) {
            message.error(`锁定测试失败: ${error.message || '未知错误'}`);
        }
    };


    // 调用方法并条转详情页面
    const handleCreateTestCase = async (values: any) => {
        try {

            // 确保 Priority 是数字格式
            const priorityValue = values.priority ? parseInt(values.priority, 10) : undefined;

            // 确保 testCaseTag 是字符串数组（已经是正确的value值）
            const tagValue = Array.isArray(values.testCaseTag) ? values.testCaseTag[0] : '';

            // 处理 testSteps - 如果是数组，取第一个元素
            const testSteps = Array.isArray(values.testSteps)
                ? values.testSteps[0]
                : values.testSteps || '';

            const precondition = values.precondition || '';
            const projectString = localStorage.getItem('selectedProject');
            const selectedProject = projectString ? JSON.parse(projectString) : null;
            const savedThemeId = localStorage.getItem('activeThemeId');

            // 构造发送给后台的数据
            const apiData = {
                testId: values.testCaseId,
                testName: values.testCaseName,
                module: values.module,
                role: values.role,
                priority: priorityValue,
                tag: tagValue,
                testCaseDetail: testSteps,
                preconditions: precondition,
                expectedResult: values.expectedResults,
                projectId: selectedProject,
                suiteId: savedThemeId,
                platform: values.platform ?? 0,
                newCreate: 0
            };

            const response = await createOrUpdateTest(apiData);

            if (response?.data?.Tag === 1) {
                message.success('测试用例创建成功');
                setIsCreateDrawerVisible(false);

                // 获取后端返回的 Data 值（新创建的测试用例 ID）
                const newTestCaseId = response.data.Data;

                if (newTestCaseId) {

                    // 获取当前 suiteId
                    const currentSuiteId = typeof activeKey === 'object' && activeKey?.Id
                        ? activeKey.Id
                        : urlSuiteId || '';

                    // 构建跳转 URL 参数
                    const params = new URLSearchParams();
                    if (currentSuiteId) {
                        params.set('suiteId', currentSuiteId);
                    }

                    // 保留当前的搜索和分页参数（可选）
                    if (pagination.current > 1) {
                        params.set('page', pagination.current.toString());
                    }
                    if (searchFilters.testCaseName) {
                        params.set('testCaseName', searchFilters.testCaseName);
                    }
                    if (selectedMapType !== undefined) {
                        params.set('mapType', selectedMapType.toString());
                    }

                    // 构建跳转 URL - 使用后端返回的 Data 值作为详情页 ID
                    const detailUrl = `/suite/Detail/${newTestCaseId}?${params.toString()}`;

                    // 方案1：在当前窗口跳转
                    navigate(detailUrl);

                    // 方案2：如果需要在新窗口打开，可以使用 window.open
                    // window.open(detailUrl, '_blank');

                } else {
                    // 如果没有返回 ID，则刷新表格数据
                    if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) {
                        fetchTestCases(activeKey.Id);
                    }
                }
            } else {
                message.error(response?.data?.Message || '创建失败');
            }
        } catch (error) {
            console.error('创建测试用例失败:', error);
            message.error('创建失败，请重试');
        }
    };

    // 删除测试用例
    const handleDeleteScript = async () => {
        if (selectedRowKeys.length === 0) {
            message.error('请先选择要删除的测试用例');
            return;
        }

        const suiteId = typeof activeKey === 'object' && activeKey?.Id ? activeKey.Id : (urlSuiteId || '');
        if (!suiteId) {
            message.error('请先选择一个测试套件');
            return;
        }
        try {
            const res = await suiteDeleteTestCase({
                ids: selectedRowKeys.join(','),
                suiteId: suiteId,
            });

            if (res.data && res.data.Tag !== 1) {
                message.error(res.data?.Message || '删除失败');
                return;
            }

            message.success('删除成功');
            // 刷新表格数据
            if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) {
                // 使用当前激活主题的ID重新获取数据
                fetchTestCases(activeKey.Id);
            } else if (urlSuiteId) {
                // 如果URL中有suiteId，使用URL中的ID
                fetchTestCases(urlSuiteId);
            } else {
                // 没有有效ID时，清空表格数据
                setTestCases([]);
            }

            // 清空已选择的行
            setSelectedRowKeys([]);
        } catch (error: any) {
            message.error(`删除失败: ${error.message || '未知错误'}`);
        }
    };

    // 批量运行测试用例
    const handleRunBatch = async () => {
        // if (!activeKey || typeof activeKey !== 'object' || !activeKey.Id) {
        //   message.error('请先选择一个主题');
        //   return;
        // }

        if (selectedRowKeys.length === 0) {
            message.error('请选择要运行的测试用例');
            return;
        }

        // 检查选中的行中是否包含Manual状态的测试用例

        const testGroupId = stateGroupId || searchParams.get('groupId');
        if (!testGroupId) {
            message.error('groupId is missing');
            return;
        }

        try {
            const res = await CreateTestGroupRunHistory({
                testGroupId: testGroupId,
                totalCaseCount: selectedRowKeys.length,
            });

            if (res.data && res.data.Tag === 1) {
                message.success(`已启动 ${selectedRowKeys.length} 个测试用例运行`);
                // 展开手风琴并触发数据更新
                setIsAccordionExpanded(true);
                refetchQueueData();
            } else {
                message.error(res.data?.Message || '批量启动测试失败');
            }
        } catch (error: any) {
            message.error(`批量启动测试失败: ${error.message || '未知错误'}`);
        }
    };

    // ── Spec: restore-llm-fallback-with-throttling-and-incremental-harness
    // Task 6 SubTask 6.1 — suite-level harness + diagnostic closed-loop handlers.
    //
    // getCurrentSuiteId: resolve the active suite ID from activeKey (SuiteItem)
    //   or the URL ?suiteId=... param. Returns '' if neither is set.
    // getCurrentProjectId: resolve the active project ID from activeKey.ProjectId.
    //   Returns '' if activeKey is not a SuiteItem (e.g. still loading).
    // startHarnessJob: shared entry point — kicks off a harness pipeline run
    //   (runSuite / runCase / reProbe) and starts polling /api/Harness/Status.
    //   The label is shown in the toolbar so the user knows which button fired.
    // stopHarnessPoll: clears the 2s interval timer (called on unmount + when
    //   the job reaches a terminal status).
    // handleHarnessSuiteClick: dropdown menu click → runSuite with the chosen
    //   strategy (harness_suite / reprobe_source / reprecheck / full_reharness).
    //   full_reharness is destructive — confirm via Modal.confirm first.
    // handleReProbeSourceClick: re-probe source for the active project.
    // handleHarnessThisCaseClick: per-case "Harness This Case" icon button —
    //   runCase with default stages (standardize + resolver).
    // handleDiagnosticReportClick: open the diagnostic modal for a failed case.
    //   Fetches getAiSuggestion(testCaseId, suiteId) → parses into
    //   { what_failed, why_it_failed, quick_fix, timeline }.
    // handleRerunCaseClick: "Rerun this case" button inside the diagnostic
    //   modal — calls the existing createTestCaseRun API to re-execute the case.
    const getCurrentSuiteId = (): string => {
        if (typeof activeKey === 'object' && activeKey?.Id) {
            return String(activeKey.Id);
        }
        return urlSuiteId ?? '';
    };

    const getCurrentProjectId = (): string => {
        if (typeof activeKey === 'object' && activeKey?.ProjectId) {
            return String(activeKey.ProjectId);
        }
        return '';
    };

    const stopHarnessPoll = () => {
        if (harnessPollTimer) {
            clearInterval(harnessPollTimer);
            setHarnessPollTimer(null);
        }
    };

    const startHarnessJob = async (
        label: string,
        startFn: () => Promise<{ jobId: string; status: string }>
    ) => {
        if (harnessJobStatus && harnessJobStatus.Status === 'running') {
            message.warning(`Harness job already running: ${harnessJobLabel}`);
            return;
        }
        try {
            const result = await startFn();
            if (!result?.jobId) {
                message.error('Harness job failed to start — no jobId returned');
                return;
            }
            setHarnessJobLabel(label);
            message.success(`${label} started (jobId=${result.jobId.slice(0, 8)})`);
            // Poll every 2s for status updates.
            const poll = async () => {
                try {
                    const status = await getHarnessJobStatus(result.jobId);
                    setHarnessJobStatus(status);
                    if (status.Status === 'success') {
                        message.success(`${label} completed successfully`);
                        stopHarnessPoll();
                        setHarnessJobStatus(null);
                        setHarnessJobLabel('');
                        // Refresh the test case list to surface any status changes.
                        const suiteId = getCurrentSuiteId();
                        if (suiteId) fetchTestCases(suiteId);
                    } else if (status.Status === 'failed' || status.Status === 'cancelled') {
                        message.error(`${label} ${status.Status}: ${status.Error ?? ''}`);
                        stopHarnessPoll();
                        setHarnessJobStatus(null);
                        setHarnessJobLabel('');
                    }
                } catch {
                    // Swallow poll errors — the next tick will retry.
                }
            };
            poll();
            const timer = setInterval(poll, 2000);
            setHarnessPollTimer(timer);
        } catch (error: any) {
            message.error(`${label} failed: ${error.message || 'unknown error'}`);
        }
    };

    const handleHarnessSuiteClick = async (strategy: HarnessSuiteStrategy) => {
        const suiteId = getCurrentSuiteId();
        if (!suiteId) {
            message.error('Please select a suite first');
            return;
        }
        const item = HARNESS_SUITE_STRATEGY_ITEMS.find((i) => i.key === strategy);
        const label = item?.label ?? 'Harness Suite';

        // full_reharness is destructive — confirm before triggering.
        if (strategy === 'full_reharness') {
            Modal.confirm({
                title: 'Full Re-harness',
                content: 'This will regenerate ALL cases in this suite (all 8 stages). Existing cases may be overwritten. Continue?',
                okText: 'Yes, full re-harness',
                okType: 'danger',
                cancelText: 'Cancel',
                onOk: () => {
                    startHarnessJob(label, () =>
                        harnessRunSuite({ suiteId, strategy, staleOnly: harnessStaleOnly })
                    );
                },
            });
            return;
        }
        startHarnessJob(label, () =>
            harnessRunSuite({ suiteId, strategy, staleOnly: harnessStaleOnly })
        );
    };

    const handleReProbeSourceClick = async () => {
        const projectId = getCurrentProjectId();
        if (!projectId) {
            message.error('Please select a project first');
            return;
        }
        startHarnessJob('Re-probe Source', () => harnessReProbe({ projectId }));
    };

    const handleHarnessThisCaseClick = async (record: TestCase) => {
        const caseId = record.Id;
        if (!caseId) {
            message.error('Test case ID is missing');
            return;
        }
        startHarnessJob(`Harness Case #${caseId}`, () =>
            harnessRunCase({ caseId })
        );
    };

    const handleDiagnosticReportClick = async (record: TestCase) => {
        setDiagnosticModalCase(record);
        setDiagnosticReport(null);
        setDiagnosticLoading(true);
        try {
            const suiteId = getCurrentSuiteId();
            const res = await getAiSuggestion(record.Id, suiteId);
            const data = res?.data?.Data ?? res?.data;
            // The AI suggestion endpoint returns either a structured object or
            // a JSON string in DiagnosticReport. Try both shapes.
            const parsed = parseDiagnosticReport(
                typeof data === 'string' ? data : data?.DiagnosticReport
            );
            setDiagnosticReport(parsed ?? data ?? null);
        } catch (error: any) {
            // Silent failure — the modal still opens with a fallback message.
            setDiagnosticReport({ what_failed: 'Diagnostic report not yet ready for this case.' });
        } finally {
            setDiagnosticLoading(false);
        }
    };

    const handleRerunCaseClick = async () => {
        if (!diagnosticModalCase) return;
        const record = diagnosticModalCase;
        const suiteId = getCurrentSuiteId();
        if (!suiteId) {
            message.error('Suite ID is missing — cannot rerun case');
            return;
        }
        try {
            const res = await createTestCaseRun({
                TestCaseId: record.Id,
                environmentId: environmentId,
                suiteId,
            });
            if (res?.data?.Tag === 1) {
                message.success(`Rerun started for case #${record.Id}`);
                setDiagnosticModalCase(null);
                setIsAccordionExpanded(true);
                refetchQueueData?.();
            } else {
                message.error(res?.data?.Message || 'Rerun failed to start');
            }
        } catch (error: any) {
            message.error(`Rerun failed: ${error.message || 'unknown error'}`);
        }
    };

    // Cleanup the poll timers on unmount.
    useEffect(() => {
        return () => {
            if (harnessPollTimer) clearInterval(harnessPollTimer);
        };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // handleAssociateSuite
    const handleAssociateSuite = async () => {
        setIsBatchModalVisible(true);
    };


    // 关闭抽屉
    const closeDrawer = () => {
        setDrawerVisible(false);
    };

    // 保存表单数据
    const handleSave = (values: DrawerFormValues) => {

        // 构造API所需的参数
        const apiParams = {
            ...values,
            // 其他可能需要的参数
        };

        // 调用API保存数据
        (async () => {
            try {
                const res = await createSuiteUpdate(apiParams);
                if (res.data?.Tag === 1) {
                    message.success('保存成功');

                    // 刷新主题列表
                    const refreshedData = await refetch();

                    // 更新activeKey以反映最新数据
                    if (
                        typeof activeKey === 'object' &&
                        activeKey !== null &&
                        refreshedData?.data?.Data
                    ) {
                        const updatedItem = refreshedData.data.Data.find(
                            (item: SuiteItem) => item.Id === activeKey.Id,
                        );
                        if (updatedItem) {
                            setActiveKey(updatedItem);
                        }
                    }

                    closeDrawer();
                } else {
                    message.error(res.data?.Message || '保存失败');
                }
            } catch (error: any) {
                message.error(`保存失败: ${error.message || '未知错误'}`);
            }
        })();
    };


    // 关闭创建测试套件弹框
    const closeCreateModal = () => {
        setIsCreateModalOpen(false);
    };

    // 处理创建测试套件表单提交
    const handleCreateModalOk = async (values: Record<string, any>) => {
        try {
            // 构造API所需的参数
            const apiParams = {
                ...values,
                projectId: getSelectedProject(),
            };

            // 调用API创建测试套件
            const res = await suiteCreate(apiParams);
            if (res.data && res.data.Tag === 1) {
                message.success('创建成功');
                refetch(); // 刷新主题列表
                closeCreateModal();
            } else {
                message.error(res.data?.Message || '创建失败');
            }
        } catch (error: any) {
            message.error(`创建失败: ${error.message || '未知错误'}`);
        }
    };



    // 新增：获取队列数据的函数--手风琴，增加5秒自动刷新
    const fetchQueueData = async () => {
        try {
            const response = await gestSuiteetTestCaseQueueList({ projectId: getSelectedProject() });
            return response.data;
        } catch (error) {
            console.error('获取运行队列数据失败:', error);
            return { Total: 0, Data: [] };
        }
    };

    // 新增：使用useQuery管理队列数据，设置5秒自动刷新
    const {
        data: queueData,
        isLoading,
        isError,
        refetch: refetchQueueData,
    } = useQuery('testCaseQueueList', fetchQueueData, {
        staleTime: 0, // 禁用缓存
        refetchInterval: 5000, // 每5秒自动刷新
        notifyOnChangeProps: ['data'],
        refetchOnWindowFocus: false, // 窗口获取焦点时不重新获取
    });

    // Task 11: 实时运行数据 — 跨所有Suite的Running(RunStatus=2)用例，5秒轮询
    const fetchLiveRuns = async (): Promise<LiveRunItem[]> => {
        try {
            const response = await getLiveRuns();
            return response.data?.Data ?? [];
        } catch (error) {
            console.error('获取实时运行数据失败:', error);
            return [];
        }
    };

    const { data: liveRunsData } = useQuery('liveRuns', fetchLiveRuns, {
        staleTime: 0,
        refetchInterval: 5000, // 每5秒自动刷新
        notifyOnChangeProps: ['data'],
        refetchOnWindowFocus: false,
    });

    // Task 11: 实时运行用例列表（仅当有数据时才渲染卡片）
    const liveRuns: LiveRunItem[] = useMemo(() => {
        return Array.isArray(liveRunsData) ? liveRunsData : [];
    }, [liveRunsData]);

    // 刷新按钮点击处理 - 保持手风琴状态
    const handleRefresh = async () => {
        setTimeout(() => setIsAccordionExpanded(true), 0);
        refetchQueueData();
        message.success('队列数据已刷新');
    };

    // 添加处理点击事件的函数
    const handleStatClick = useCallback((type: 'pass' | 'fail' | 'total') => {
        // 设置RunResult搜索条件：pass->1, fail->2, total->''
        const runResultValue = type === 'pass' ? '1' : type === 'fail' ? '2' : '';

        // 创建新的搜索条件对象
        const newSearchFilters = {
            ...searchFilters,
            runResult: runResultValue,
        };

        setSearchFilters(newSearchFilters);

        // 立即触发数据获取（通过修改分页）
        setPagination(prev => ({
            ...prev,
            current: 1 // 重置到第一页
        }));

    }, [searchFilters]); // 添加依赖

    // 新增：将API数据映射到RunningQueueItem格式，添加SuiteName
    const mapQueueDataToRunningQueue = (
        data: QueueItem[],
    ): RunningQueueItem[] => {
        return data.map((item) => ({
            Id: item.Id,
            key: item.Id,
            testCaseId: item.TestId,
            suite: item.SuiteName || '-', // 使用SuiteName或默认值
            testCaseName: item.TestName,
            module: item.Module,
            status: getStatusText(item.RunStatus),
            StartRunTime: item.StartRunTime,
            EndRunTime: item.EndRunTime,
            // 假设runLogId和batchRunId从API获取或生成
            runLogId: item.Id,
            batchRunId: item.Id,
            EnvironmentName: item.EnvironmentName,
            EnvironmentId: item.EnvironmentId,
        }));
    };
    // 新增：状态码转文本的辅助函数
    const getStatusText = (statusCode: number | string): string => {
        const code = typeof statusCode === 'string' ? parseInt(statusCode, 10) : statusCode;
        switch (code) {
            case 0:
                return 'No Run';
            case 1:
                return 'No Start';
            case 2:
                return 'Running';
            case 3:
                return 'Finished';
            case 4:
                return 'Deferred';
            default:
                return 'Unknown';
        }
    };

    // 新增：组件加载时处理队列数据
    useEffect(() => {
        if (queueData && queueData.Data) {
            const mappedData = mapQueueDataToRunningQueue(queueData.Data);
            setRunningQueueData(mappedData);
        }
    }, [queueData]);


    useEffect(() => {

        let suiteIdToLoad = '';

        if (activeKey && typeof activeKey === 'object' && 'Id' in activeKey) {
            suiteIdToLoad = activeKey.Id;
        } else if (urlSuiteId) {
            suiteIdToLoad = urlSuiteId;
        }

        if (suiteIdToLoad) {
            // 延迟执行，避免频繁请求
            const timer = setTimeout(() => {
                fetchTestCases(suiteIdToLoad);
            }, 300);

            return () => clearTimeout(timer);
        }
    }, [searchFilters]);





    // 右侧内容渲染
    const renderRightContent = () => {
        return (
            <div className="rightPanel">
                {/* 顶部区域 */}
                {!isDetailPage && (
                    <div className="top">
                        <TopHead
                            statsInfo={statsInfo === null ? undefined : statsInfo}
                            onClickStat={handleStatClick}
                            onConfirm={onConfirmClick}
                            onSetEnvironmentId={setEnvironmentId}
                            onLockedSearch={handleLockedSearch}
                            accountCount={accountCount}
                            suiteName={currentSuiteName} // 传递当前选中的项目名称
                        />

                        <div className="search">
                            <SearchPanel
                                onSearch={handleSearch}
                                onReset={handleReset}
                                loading={searchLoading}
                                libraries={libraryData?.Data || []}
                            />
                        </div>
                    </div>
                )}

                {/* UI Drift Recovery card — project-level, always visible
                    (both the suite list view and the suite detail view). */}
                <DriftRecoveryCard
                    getEnvironmentId={() => environmentId}
                    driftBaselineVersion={driftBaselineVersion}
                    onRecovered={() => {
                        const suiteId =
                            typeof activeKey === 'object' && activeKey?.Id
                                ? activeKey.Id
                                : urlSuiteId;
                        if (suiteId) fetchTestCases(String(suiteId));
                    }}
                />

                {/* 根据当前路径决定是否显示表格区域 */}
                {isDetailPage ? (
                    <Outlet />
                ) : (
                    <>
                        {/* Task 11: Live Runs / 实时运行 — 仅当有运行中用例时显示 */}
                        {liveRuns.length > 0 && (
                            <Card
                                bordered
                                size="small"
                                style={{
                                    marginBottom: 12,
                                    borderColor: '#323248',
                                }}
                                styles={{
                                    header: {
                                        backgroundColor: '#323248',
                                        color: '#fff',
                                        borderBottom: 'none',
                                        padding: '8px 16px',
                                        minHeight: 36,
                                    },
                                    body: { padding: 0 },
                                }}
                                title={
                                    <span style={{ color: '#fff', fontWeight: 600 }}>
                                        Live Runs / 实时运行
                                        <Tag
                                            color="#52c41a"
                                            style={{ marginLeft: 8, borderRadius: 10 }}
                                        >
                                            {liveRuns.length}
                                        </Tag>
                                    </span>
                                }
                            >
                                <Table<LiveRunItem>
                                    columns={liveRunsColumns}
                                    dataSource={liveRuns}
                                    rowKey={(record) => record.Id}
                                    bordered
                                    size="small"
                                    pagination={false}
                                    scroll={{ y: 240 }}
                                />
                            </Card>
                        )}
                        <div className="table">
                            <div className="choose">
                                <div className="choose-left">

                                </div>

                            </div>

                            {/* 添加统计信息组件 */}
                            <div>
                                <StatisticsInfo
                                    releaseVersion={selectedVersion}
                                    mapType={selectedMapType}
                                    onMapTypeChange={onMapTypeChange}
                                />
                            </div>


                            <div className={styles.tableWrapper} style={{ marginTop: "-100px" }}>
                                <div className={styles.tableContainer}>
                                    <Table<TestCase>
                                        className={`${styles.customTable} ${styles.fixedRowHeight} expanded-row-full-height`}
                                        columns={columns}
                                        dataSource={testCases}
                                        rowKey={(record) => record.Id}
                                        pagination={false}
                                        scroll={{ x: 2000, y: 'calc(100vh - 360px)' }}
                                        bordered
                                        rowSelection={rowSelection}
                                        onRow={handleRowClick}
                                        rowClassName={getRowClassName}
                                        // style={{ flex: 1, background: '#fff' }}
                                        locale={{
                                            emptyText: (
                                                <Empty
                                                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                                                    description="No Data"
                                                />
                                            ),
                                        }}
                                    />
                                </div>
                                <div className={styles.paginationBar}>
                                    <CustomPagination
                                        align="start"
                                        current={pagination.current}
                                        pageSize={pagination.pageSize}
                                        total={pagination.total}
                                        onChange={handlePageChange}
                                        showSizeChanger={true}
                                        showQuickJumper={false}
                                        showTotal={(total) => `Total ${total} items`}
                                        compactPageAnchors
                                    />
                                </div>
                            </div>
                        </div>
                    </>
                )}
            </div>
        );
    };

    // 运行队列表格列配置（移除Test Steps列）
    const runningQueueColumns = [
        {
            title: 'Test CaseID',
            dataIndex: 'testCaseId',
            key: 'testCaseId',
            width: 200,
            render: (id: string) => (id && id.trim() ? id : '-'),
        },
        {
            title: 'Suite',
            dataIndex: 'suite',
            key: 'suite',
            width: 200,
        },
        {
            title: 'Environment',
            dataIndex: 'EnvironmentName',
            key: 'EnvironmentName',
            width: 200,
        },
        {
            title: 'Test Case Name',
            dataIndex: 'testCaseName',
            key: 'testCaseName',
            width: 200,
            render: (name: string) => (name && name.trim() ? name : '-'),
        },
        // {
        //     title: 'Module',
        //     dataIndex: 'module',
        //     key: 'module',
        //     width: 250,
        // },
        {
            title: 'Status',
            dataIndex: 'status',
            key: 'status',
            width: 200,
            render: (status: string, record: RunningQueueItem) => {
                let statusContent;

                if (status === 'No Run') {
                    statusContent = (
                        <>
                            <div className="line"></div>
                            <div className="font">No Run</div>
                        </>
                    );
                } else if (status === 'No Start') {
                    statusContent = (
                        <>
                            <div className="line startbg"></div>
                            <div className="font start">No Start</div>
                        </>
                    );
                } else if (status === 'Running') {
                    statusContent = (
                        <>
                            <div className="line runningbg"></div>
                            <div className="font running">Running</div>
                        </>
                    );
                } else if (status === 'Finished') {
                    statusContent = (
                        <>
                            <div className="line finishbg"></div>
                            <div className="font finish">Finished</div>
                        </>
                    );
                } else if (status === 'Deferred') {
                    statusContent = (
                        <>
                            <div className="line startbg"></div>
                            <div className="font start">Deferred</div>
                        </>
                    );
                }

                return (
                    <div className="statusName">
                        {statusContent}
                        {status === 'Deferred' ? (
                            <div style={{ color: '#e6a23c', fontSize: 12 }}>
                                Waiting for upstream
                            </div>
                        ) : record.status !== 'No Start' ? (
                            <div style={{ color: '#ADAFAF' }}>
                                Run time {record.StartRunTime ? dayjs(record.StartRunTime).format('HH:mm') : '--'}
                            </div>
                        ) : (
                            ''
                        )}
                    </div>
                );
            },
        },
    ];

    // Task 11: 实时运行列表列定义 — 中英文对照
    const liveRunsColumns = [
        {
            title: 'Test Case Name / 用例名称',
            dataIndex: 'TestName',
            key: 'TestName',
            width: 240,
            render: (text: string) => (text && text.trim() ? text : '-'),
        },
        {
            title: 'Suite / 套件',
            dataIndex: 'SuiteName',
            key: 'SuiteName',
            width: 180,
            render: (text: string) => (text && text.trim() ? text : '-'),
        },
        {
            title: 'Module / 模块',
            dataIndex: 'Module',
            key: 'Module',
            width: 160,
            render: (text: string) => (text && text.trim() ? text : '-'),
        },
        {
            title: 'RunGuid / 运行标识',
            dataIndex: 'RunGuid',
            key: 'RunGuid',
            width: 220,
            render: (text: string) => (text && text.trim() ? text : '-'),
        },
        {
            title: 'Start Time / 开始时间',
            dataIndex: 'StartRunTime',
            key: 'StartRunTime',
            width: 180,
            render: (text: string) =>
                text ? dayjs(text).format('YYYY-MM-DD HH:mm:ss') : '-',
        },
    ];

    useEffect(() => {
        const handleScroll = () => {
            const fixedEl = document.getElementById('fixed-box');
            const scale = 0.2;
            if (fixedEl) {
                fixedEl.style.bottom = `${window.scrollY * (-1 - scale)}px`;
            }
        };
        window.addEventListener('scroll', handleScroll);
        return () => window.removeEventListener('scroll', handleScroll);
    }, []);

    return (
        <div className='container'>
            <div className='toper'>
                <Flex align="middle" gap="16px" style={{ flex: 1 }}>
                    <div className='backImg' onClick={goBack}>
                        <img src={back} alt="Card" className='Img' />
                    </div>

                    <h1>{stateGroupName || currentSuiteName}</h1>

                </Flex>
                <Space size="small">
                    <Button type="link" size="small" icon={<PlusOutlined />} onClick={() => setIsCreateDrawerVisible(true)}>New Test Case</Button>
                    <Divider type="vertical" />
                    <Button type="link" size="small" icon={<ThunderboltOutlined />} onClick={() => handleConfirm}>Optimize Cases</Button>
                    <Divider type="vertical" />
                    <Button type="link" size="small" icon={<LockOutlined />} onClick={handleLockScripts}>Lock Script</Button>
                    <Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={handleDeleteScript}>Delete</Button>
                    <Divider type="vertical" />
                    <Button type="link" size="small" icon={<LinkOutlined />} onClick={handleAssociateSuite}>Associate Suite</Button>
                    <Divider type="vertical" />
                    <Button type="link" size="small" style={{ color: '#52c41a' }} icon={<PlayCircleOutlined />} onClick={handleRunBatch}>Run Test Case With Log</Button>
                    <Button type="link" size="small" className={PRIMARY_CTA_GRADIENT_CLASS} style={primaryCtaButtonStyle} icon={<CaretRightOutlined />} onClick={handleRunBatch}>Batch Run Test Case</Button>
                    {/* Spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 6 SubTask 6.1
                        Suite-level harness entry points. "Harness Suite" dropdown has 5 strategies
                        (harness_suite / standardize_resolver_only / reprobe_source / reprecheck /
                        full_reharness). "Re-probe Source" re-scans project source code. Both return
                        jobId immediately; poll status every 2s.
                        Task 15.6: StaleOnly checkbox skips fresh cases (only re-standardize cases
                        modified since the last harness run) for incremental workflows. */}
                    <Divider type="vertical" />
                    <Tooltip
                        title="Skip Fresh Cases (only standardize cases modified since last harness run)"
                        placement="bottom"
                    >
                        <Checkbox
                            checked={harnessStaleOnly}
                            onChange={(e) => setHarnessStaleOnly(e.target.checked)}
                            disabled={!!harnessJobStatus && harnessJobStatus.Status === 'running'}
                            style={{ fontSize: 12 }}
                        >
                            Stale Only
                        </Checkbox>
                    </Tooltip>
                    <Dropdown
                        overlay={
                            <Menu
                                onClick={({ key }) => handleHarnessSuiteClick(key as HarnessSuiteStrategy)}
                            >
                                {HARNESS_SUITE_STRATEGY_ITEMS.map((item) => (
                                    <Menu.Item key={item.key}>
                                        <Tooltip title={item.tooltip} placement="right">
                                            <span>{item.label}</span>
                                        </Tooltip>
                                    </Menu.Item>
                                ))}
                            </Menu>
                        }
                        trigger={['click']}
                    >
                        <Button
                            type="link"
                            size="small"
                            icon={<ToolOutlined />}
                            disabled={!!harnessJobStatus && harnessJobStatus.Status === 'running'}
                        >
                            Harness Suite <DownOutlined />
                        </Button>
                    </Dropdown>
                    <Button
                        type="link"
                        size="small"
                        icon={<FileSearchOutlined />}
                        onClick={handleReProbeSourceClick}
                        disabled={!!harnessJobStatus && harnessJobStatus.Status === 'running'}
                    >Re-probe Source</Button>
                    {harnessJobStatus && harnessJobStatus.Status === 'running' && (
                        <span style={{ fontSize: 12, color: '#0958d9' }}>
                            <Spin size="small" style={{ marginRight: 4 }} />
                            {harnessJobLabel}: {harnessJobStatus.CurrentStage ?? 'starting...'}
                        </span>
                    )}
                </Space>
            </div>
            <div className="site">

                {/* 左侧导航栏 */}
                {/* {!isDetailPage && (
                <div className="leftPanel">
                    <ThemeTest
                        dropdownItems={navList}
                        activeKey={activeKey}
                        onNavClick={(item) => handleNavClick(item as SuiteItem)}
                        onDeleteClick={deleteTheme}
                        selectedId={
                            typeof activeKey === 'object' && activeKey?.Id
                                ? activeKey.Id
                                : urlSuiteId
                        }
                        onOpenCreateModal={openCreateModal} // 传递打开创建弹框的函数
                    />
                </div>
            )} */}

                {/* 右侧面板 */}
                {renderRightContent()}

                {/* 自定义向上展开的手风琴 */}
                <div
                    id="fixed-box"
                    data-expanded={isAccordionExpanded ? 'true' : 'false'}
                    className={styles.accordionContainer}
                    style={{
                        height: isAccordionExpanded ? '60vh' : 'auto',
                        maxHeight: isAccordionExpanded ? '500px' : '48px',
                    }}
                >
                    {/* 标题栏 */}
                    <div
                        className={styles.accordionHeader}
                        onClick={() => setIsAccordionExpanded(!isAccordionExpanded)}
                    >
                        <div className={styles.accordionTitle}>
                            <span>
                                Running Queue <span className="count">{getRunningCount()}</span>/
                                {getTotalCount()}
                            </span>

                            <div className="running-queue-actions" style={{ display: 'flex', gap: 8, alignItems: 'center', flexShrink: 0 }}>
                                <Button type="link" size="small" style={{ color: '#52c41a' }} icon={<CaretRightOutlined />} onClick={(e) => { e.stopPropagation(); handleForceRunQueue(); }} disabled={selectedQueueRowKeys.length === 0}>Force run</Button>
                                <Button type="link" size="small" danger icon={<StopOutlined />} onClick={handleCancelQueueRun} disabled={selectedQueueRowKeys.length === 0}>Force Cancel</Button>
                                <Button type="link" size="small" icon={<RedoOutlined />} onClick={(e) => { e.stopPropagation(); handleRefresh(); }}>Refresh</Button>
                                <DownOutlined
                                    style={{
                                        transition: 'transform 0.3s',
                                        transform: `rotate(${isAccordionExpanded ? '180deg' : '0deg'})`,
                                    }}
                                />
                            </div>
                        </div>
                    </div>

                    {/* 内容区域 - 向上展开 */}
                    <div
                        className={styles.accordionContent}
                        style={{
                            maxHeight: isAccordionExpanded ? '100%' : '0',
                            opacity: isAccordionExpanded ? 1 : 0,
                            padding: isAccordionExpanded ? '16px' : '0 16px',
                        }}
                    >
                        <div style={{ color: '#006BD3', marginBottom: 12 }}>
                            <ExclamationCircleOutlined /> The locked script will not generate
                            new scripts.
                        </div>

                        {isLoading ? (
                            <div style={{ padding: 20, textAlign: 'center' }}>Loading...</div>
                        ) : isError ? (
                            <div style={{ padding: 20, color: 'red', textAlign: 'center' }}>
                                Failed to load queue data
                            </div>
                        ) : (
                            <Table
                                columns={runningQueueColumns}
                                dataSource={runningQueueData}
                                rowKey="Id" // 使用运行队列项的 ID 作为行键
                                bordered
                                className={styles.runningQueueTable}
                                scroll={{ y: 'calc(100% - 60px)' }}
                                pagination={false}
                                rowSelection={runningQueueRowSelection}
                            />
                        )}
                    </div>
                </div>

                {/* 固定在底部的弹框 */}
                {bottomDrawerVisible && (
                    <div
                        className={`${styles.bottomDrawer} ${bottomDrawerVisible ? 'open' : ''}`}
                    >
                        <div className={styles.bottomDrawerHeader}>
                            <h3>{bottomDrawerTitle}</h3>
                            <CloseOutlined
                                className={styles.bottomDrawerCloseBtn}
                                onClick={() => setBottomDrawerVisible(false)}
                            />
                        </div>
                        <div
                            className={styles.bottomDrawerContent}
                            dangerouslySetInnerHTML={{ __html: bottomDrawerContent || '' }}
                        />
                    </div>
                )}
                {/* 设置抽屉组件 */}
                <SettingsDrawer
                    visible={isDrawerVisible}
                    onClose={closeDrawer}
                    onSave={handleSave}
                    initialValues={drawerInitialValues}
                />
                <StatusModal
                    visible={isStatusOpen}
                    statusData={statusData || []}
                    onCancel={() => setIsStatusOpen(false)}
                />

                {/* 创建测试套件弹框 */}
                <ActionModal
                    title="New Test Case Suite"
                    visible={isCreateModalOpen}
                    onOk={handleCreateModalOk}
                    onCancel={closeCreateModal}
                    confirmText="Confirm"
                    fields={createFields}
                    values={createFormValues}
                    onChange={(values) =>
                        setCreateFormValues(values as { name: string; description: string })
                    }
                />
                {/**/}
                {/* <NoEditDrawer
        visible={noEditDrawerVisible}
        onClose={() => setNoEditDrawerVisible(false)}
        onSave={() => { }}
        initialValues={noEditInitialValues as NoEditDrawerFormValues}
      /> */}

                <ActionModal
                    title="Associate Suite"
                    visible={isBatchModalVisible}
                    onOk={handleBatchAddToSuite}
                    onCancel={() => setIsBatchModalVisible(false)}
                    confirmText="Confirm"
                    fields={getBatchFormFields()}
                    values={batchFormValues}
                    onChange={(values) => setBatchFormValues(values as any)}
                />

                {/* ConfirmModal组件 */}
                <ConfirmModalCreate
                    visible={isCreateModalVisible}
                    onCancel={() => setIsCreateModalVisible(false)}
                    onConfirm={handleApply}
                    onSaveDraft={handleSaveDraft}
                    testCase={selectedTestCase}
                    breakingChangeData={breakingChangeData}
                    apiResponseData={
                        breakingChangeData && selectedTestCase
                            ? {
                                BreakingChange: breakingChangeData,
                                TestCaseList: [selectedTestCase],
                            }
                            : null
                    }
                />

                {/* 创建测试用例抽屉 */}
                <CreateTestCaseDrawer
                    visible={isCreateDrawerVisible}
                    onClose={() => {
                        setIsCreateDrawerVisible(false);
                    }}
                    onSubmit={handleCreateTestCase}
                    defaultPlatform={defaultPlatform}
                />

                <ConfirmModalDU
                    visible={isUpdateModalVisible || isDeleteModalVisible}
                    onCancel={() => {
                        setIsUpdateModalVisible(false);
                        setIsDeleteModalVisible(false);
                    }}
                    onConfirm={handleApply}
                    onSaveDraft={handleSaveDraft}
                    testCase={selectedTestCase}
                    breakingChangeData={breakingChangeData}
                    apiResponseData={
                        breakingChangeData && selectedTestCase
                            ? {
                                BreakingChange: breakingChangeData,
                                TestCaseList: [selectedTestCase],
                            }
                            : null
                    }
                />

                {/* 修改标签 */}
                {isTagNameDrawerVisible && (
                    <div
                        className="tagNameDrawer"
                        style={{
                            position: 'fixed',
                            top: `${drawerPosition.top}px`,
                            left: `${drawerPosition.left}px`,
                            transform: 'none',
                            zIndex: 1000,
                            backgroundColor: 'white',
                            border: '1px solid #d9d9d9',
                            borderRadius: '6px',
                            boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)',
                            padding: '16px',
                            minWidth: '220px',
                        }}
                    >
                        <div className="tagNameTitle">Tag Name</div>
                        <div className="">
                            <Input
                                placeholder="please input tag name"
                                value={tagName}
                                onChange={(e) => setTagName(e.target.value)}
                            />
                        </div>
                        <div className="tagFooter">
                            <div
                                className="tagCancel"
                                onClick={() => toggleTagNameDrawer(false)}
                            >
                                Cancel
                            </div>
                            <div
                                className="tagConfirm"
                                onClick={() => handleCreateOrUpdateTest()}
                            >
                                Confirm
                            </div>
                        </div>
                    </div>
                )}
            </div>
            {/* Spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 6 SubTask 6.1
                Diagnostic Report modal — opened by the "Diagnostic Report" icon button on
                failed-case rows. Shows WhatFailed / WhyItFailed / QuickFix from the
                DiagnosticReport JSON (populated by DiagnosticWorker background service).
                Includes a "Rerun this case" button that triggers createTestCaseRun. */}
            <Modal
                title={diagnosticModalCase ? `Diagnostic Report — #${diagnosticModalCase.Id} ${diagnosticModalCase.TestName}` : 'Diagnostic Report'}
                open={!!diagnosticModalCase}
                onCancel={() => setDiagnosticModalCase(null)}
                footer={[
                    <Button key="close" onClick={() => setDiagnosticModalCase(null)}>Close</Button>,
                    <Button
                        key="rerun"
                        type="primary"
                        icon={<CaretRightOutlined />}
                        onClick={handleRerunCaseClick}
                    >
                        Rerun this case
                    </Button>,
                ]}
                width={720}
            >
                {diagnosticLoading ? (
                    <div style={{ textAlign: 'center', padding: 40 }}>
                        <Spin tip="Loading diagnostic report..." />
                    </div>
                ) : diagnosticReport ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                        <div>
                            <strong style={{ color: '#ff4d4f' }}>What failed:</strong>
                            <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                                {diagnosticReport.what_failed || diagnosticReport.WhatFailed || 'N/A'}
                            </div>
                        </div>
                        <div>
                            <strong style={{ color: '#fa8c16' }}>Why it failed:</strong>
                            <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                                {diagnosticReport.why_it_failed || diagnosticReport.WhyItFailed || 'N/A'}
                            </div>
                        </div>
                        <div>
                            <strong style={{ color: '#52c41a' }}>Quick fix:</strong>
                            <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>
                                {diagnosticReport.quick_fix || diagnosticReport.QuickFix || 'N/A'}
                            </div>
                        </div>
                        {Array.isArray(diagnosticReport.timeline) && diagnosticReport.timeline.length > 0 && (
                            <div>
                                <strong>Timeline:</strong>
                                <ul style={{ marginTop: 4, paddingLeft: 20 }}>
                                    {diagnosticReport.timeline.slice(0, 10).map((ev: any, idx: number) => (
                                        <li key={idx}>
                                            {ev.timestamp ? `[${ev.timestamp}] ` : ''}
                                            {ev.step ? `Step ${ev.step}: ` : ''}
                                            {ev.event || JSON.stringify(ev)}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                        {/* P-Skill-AutoTrigger: decode-first triage — automatic,
                            evidence-backed root-cause hypotheses (skill
                            batch-run-failure-triage). Attached by the backend for
                            every failed case; rendered before Timeline so the
                            root cause reads top-down after the 3 sections. */}
                        {diagnosticReport.triage && (
                            <div style={{
                                background: '#f6ffed',
                                border: '1px solid #b7eb8f',
                                borderRadius: 8,
                                padding: '10px 12px',
                            }}>
                                <strong style={{ color: '#389e0d' }}>
                                    🧬 Decode-First Triage (auto) · 解码优先分诊:
                                </strong>
                                <div style={{ marginTop: 6, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                                    <Tag color="green">category: {diagnosticReport.triage.category ?? 'uncategorized'}</Tag>
                                    {diagnosticReport.triage.failed_step_no ? (
                                        <Tag color="blue">failed step: {diagnosticReport.triage.failed_step_no}</Tag>
                                    ) : null}
                                    {diagnosticReport.triage.label_mismatch ? (
                                        <Tag color="red">label mismatch</Tag>
                                    ) : null}
                                    {diagnosticReport.triage.hint_missing ? (
                                        <Tag color="orange">IntentHint missing</Tag>
                                    ) : null}
                                </div>
                                {diagnosticReport.triage.action_text && (
                                    <div style={{ marginTop: 8, fontSize: 12, whiteSpace: 'pre-wrap' }}>
                                        <strong>Failed step action:</strong> {diagnosticReport.triage.action_text}
                                    </div>
                                )}
                                {Array.isArray(diagnosticReport.triage.root_cause_hypotheses)
                                    && diagnosticReport.triage.root_cause_hypotheses.length > 0 && (
                                    <ol style={{ marginTop: 8, paddingLeft: 20, marginBottom: 0 }}>
                                        {diagnosticReport.triage.root_cause_hypotheses.map((h: string, idx: number) => (
                                            <li key={idx} style={{ fontSize: 12, marginBottom: 4, whiteSpace: 'pre-wrap' }}>
                                                {h}
                                            </li>
                                        ))}
                                    </ol>
                                )}
                            </div>
                        )}
                    </div>
                ) : (
                    <Empty description="No diagnostic report available for this case." />
                )}
            </Modal>
        </div>
    );
};

export default TestSuite;
