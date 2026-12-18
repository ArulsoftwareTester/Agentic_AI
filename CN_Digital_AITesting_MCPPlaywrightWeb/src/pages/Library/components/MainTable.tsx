import React, { useState, useEffect, useRef, useLayoutEffect, useCallback } from 'react';
import { Table, Button, Space, message, Drawer, Flex, Form, Input, Row, Col, Select, Tag, Empty, Tooltip, Popconfirm } from 'antd';
import { FileExcelOutlined, DeleteOutlined, UploadOutlined, PlusOutlined, CloseOutlined, UpOutlined, EllipsisOutlined, RightSquareOutlined, ClockCircleOutlined } from '@ant-design/icons';
import ActionModal from './ActionModal';
import BatchActionModal from '../../../components/CommonActionModal/ActionModal';
import TipsInfo from './TipsInfo';
import StatisticsInfo from './StatisticsInfo';
import { suiteCreate, deleteTestCase, copyLibraryTable, moveLibraryTable, createLibraryTable, addTestCaseToSuiteFromLibrary, getTestCaseByBreakingChangeId, TestCaseSaveDraft, TestCaseApply, getLibraryTable } from '@/api/projectApi';
// Role-permission handling (spec: role-permission-handling-and-case-dualization Task 5.1):
// one-click confirmation of medium-confidence privileged cases.
import { confirmRoleHandle } from '@/api/harnessService';
// import settingIcon from '../../../assets/icon/setting-icon.png';
import { UploadButton } from '@/components';
import { CustomPagination } from '../../../components/CustomPagination/CustomPagination';
import { createOrUpdateTest } from '@/api/projectApi';
import { createStyles } from 'antd-style';
import { PROJECT_NAME, PRIMARY_CTA_GRADIENT_CLASS, primaryCtaButtonStyle } from '@/constants';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import VersionTabs from './VersionTabs/VersionTabs';
import ConfirmModalCreate from './ConfirmModal/ConfirmModal_create';
import ConfirmModalDU from './ConfirmModal/ConfirmModal_DU';
import CustomModal from '@/components/CustomModal/CustomModal';
import DetailModal from '../../Preprocessing/ConfirmModal/ConfirmModal';
import * as XLSX from 'xlsx';

// 添加自定义字段配置类型
type BatchFieldConfig = {
  name: string;
  label: string;
  type: 'number' | 'text' | 'select' | 'radio' | 'password' | 'checkbox' | 'import';
  placeholder?: string;
  rules?: any[];
  options?: { value: string; label: string }[];
  customRender?: React.ReactNode;
};

interface TestCase {
  AssociateTestSuite: string;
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
  BrckingChangeId?: string; // 新增：Breaking Change ID
  RunStatus?: number; // 新增：运行状态
  Tag?: string | null;
  Token?: string | null;
  MapType?: string | number | null;
  CasetempId?: string; // 新增：CaseTempId

  // Versioned UI-drift triage (spec: versioned-baseline-drift-triage):
  // per-case verdict ("changed" | "unchanged" | "not_checked", legacy
  // "drifted"/"clean" mapped on read) + verdict version + matched detail.
  UiDriftStatus?: string | null;
  UiDriftDetail?: string | null;
  DriftBaselineVersion?: string | null;

  // Role-permission handling (spec: role-permission-handling-and-case-dualization):
  // '' | 'role_wall' | 'role_privileged' | 'needs_human' + triage detail
  // (forensic role + evidence file:line; "confirmed" after the closed loop).
  RoleHandleStatus?: string | null;
  RoleHandleDetail?: string | null;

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
  testId?: string;
}

// select下拉
interface TestSuite {
  id: string;
  name: string;
  description: string;
  caseCount: number;
  lastUpdated: string;
}

interface TestCaseTableProps {
  data: TestCase[];
  loading?: boolean;
  total?: number;
  pageSize?: number;
  current?: number;
  onChangePage?: (page: number, pageSize?: number) => void;
  refresh?: () => void;
  testSuites: TestSuite[];
  selectedTestObj?: TestSuite | null;
  refreshTestSuites: () => void;
  // 新增：Drawer控制相关的props
  isDrawerVisible: boolean;
  onToggleDrawer: (visible: boolean) => void;
  selectedTestSuiteId: string | null;
  suiteOptions?: { value: string; label: string }[];
  editTestSuite?: TestSuite | null; // 添加此行以接受 editTestSuite 属性
  onOpenSettingsDrawer: () => void; // 新增：接收打开SettingsDrawer的回调
  showWarningIcon?: boolean; // 新增：是否显示警告图标
  onDataUpdate?: (updatedData: TestCase[]) => void; // 新增：数据更新回调
  // 新增：版本和MapType相关的props
  selectedVersion?: string;
  selectedMapType?: number | undefined;
  onVersionChange?: (version: string) => void;
  onMapTypeChange?: (mapType: number | undefined) => void;
  onRefreshAll?: () => void; // 新增：刷新全部数据的回调
  onSortChange?: (field: string, order: 'asc' | 'desc') => void;
}

// 创建自定义滚动条样式和行背景色样式
const useStyle = createStyles(() => ({
  /** 独占剩余高度，保证表体+横向条在分页之上且不被裁切 */
  tableViewport: {
    flex: 1,
    minHeight: 0,
    minWidth: 0,
    display: 'flex',
    flexDirection: 'column',
    overflow: 'hidden',
    paddingBottom: 0,
  },
  customTable: {
    flex: 1,
    minHeight: 0,
    minWidth: 0,
    width: '100%',
    [`& .${PROJECT_NAME}-table-wrapper`]: {
      minWidth: 0,
    },
    [`& .${PROJECT_NAME}-table-container`]: {
      overflow: 'auto',
      scrollbarWidth: 'thin',
      scrollbarColor: '#eaeaea transparent',
      scrollbarGutter: 'stable',
      '&::-webkit-scrollbar': { width: 8, height: 8 },
      '&::-webkit-scrollbar-track': { background: 'transparent' },
      '&::-webkit-scrollbar-thumb': {
        backgroundColor: '#eaeaea',
        borderRadius: 4,
      },
    },
    [`& .${PROJECT_NAME}-table-body`]: {
      overflowX: 'auto',
      scrollbarWidth: 'thin',
      scrollbarColor: '#eaeaea transparent',
      scrollbarGutter: 'stable',
      '&::-webkit-scrollbar': { width: 8, height: 8 },
      '&::-webkit-scrollbar-track': { background: 'transparent' },
      '&::-webkit-scrollbar-thumb': { backgroundColor: '#eaeaea', borderRadius: 4 },
    },
    [`& .${PROJECT_NAME}-table-content`]: {
      overflowX: 'auto',
      scrollbarWidth: 'thin',
      scrollbarColor: '#eaeaea transparent',
      scrollbarGutter: 'stable',
      '&::-webkit-scrollbar': { width: 8, height: 8 },
      '&::-webkit-scrollbar-track': { background: 'transparent' },
      '&::-webkit-scrollbar-thumb': { backgroundColor: '#eaeaea', borderRadius: 4 },
    },
    // 基于状态的行背景色
    '& .status-new-create': {
      backgroundColor: '#F8FDF5 !important',
      '&:hover': {
        backgroundColor: '#F0F9E8 !important',
      },
    },
    '& .status-update': {
      backgroundColor: '#F9FAFF !important',
      '&:hover': {
        backgroundColor: '#F0F2FF !important',
      },
    },
    '& .status-delete': {
      backgroundColor: '#FFFFFF !important',
      '&:hover': {
        backgroundColor: '#FAFAFA !important',
      },
    },

    /* 选中行：更柔和的背景 + 过渡动画 */
    [`& .${PROJECT_NAME}-table-tbody > tr > td`]: {
      transition: 'background-color 160ms ease, box-shadow 160ms ease',
    },
    [`& .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td`]: {
      backgroundColor: 'rgba(0, 96, 218, 0.10) !important',
    },
    [`& .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected:hover > td`]: {
      backgroundColor: 'rgba(0, 96, 218, 0.14) !important',
    },

    /* 修复：固定列（右侧 Operation）在 hover/选中时保持不透明白底 + 更高层级，避免“透字”/被覆盖 */
    [`& .${PROJECT_NAME}-table-tbody > tr > td.${PROJECT_NAME}-table-cell-fix-right, 
        & .${PROJECT_NAME}-table-tbody > tr > td.${PROJECT_NAME}-table-cell-fix-right-first,
        & .${PROJECT_NAME}-table-tbody > tr > td.${PROJECT_NAME}-table-cell-fix-right-last,
        & .${PROJECT_NAME}-table-tbody > tr > td.${PROJECT_NAME}-table-cell-fix-left,
        & .${PROJECT_NAME}-table-tbody > tr > td.${PROJECT_NAME}-table-cell-fix-left-first,
        & .${PROJECT_NAME}-table-tbody > tr > td.${PROJECT_NAME}-table-cell-fix-left-last`]: {
      zIndex: 200,
      background: '#fff !important',
      backgroundColor: '#fff !important',
      backgroundClip: 'padding-box',
    },

    [`& .${PROJECT_NAME}-table-tbody > tr:hover > td.${PROJECT_NAME}-table-cell-fix-right,
        & .${PROJECT_NAME}-table-tbody > tr:hover > td.${PROJECT_NAME}-table-cell-fix-right-first,
        & .${PROJECT_NAME}-table-tbody > tr:hover > td.${PROJECT_NAME}-table-cell-fix-right-last,
        & .${PROJECT_NAME}-table-tbody > tr:hover > td.${PROJECT_NAME}-table-cell-fix-left,
        & .${PROJECT_NAME}-table-tbody > tr:hover > td.${PROJECT_NAME}-table-cell-fix-left-first,
        & .${PROJECT_NAME}-table-tbody > tr:hover > td.${PROJECT_NAME}-table-cell-fix-left-last,
        & .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td.${PROJECT_NAME}-table-cell-fix-right,
        & .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td.${PROJECT_NAME}-table-cell-fix-right-first,
        & .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td.${PROJECT_NAME}-table-cell-fix-right-last,
        & .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td.${PROJECT_NAME}-table-cell-fix-left,
        & .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td.${PROJECT_NAME}-table-cell-fix-left-first,
        & .${PROJECT_NAME}-table-tbody > tr.${PROJECT_NAME}-table-row-selected > td.${PROJECT_NAME}-table-cell-fix-left-last`]: {
      background: '#fff !important',
      backgroundColor: '#fff !important',
    },

    [`& .${PROJECT_NAME}-table-thead > tr > th.${PROJECT_NAME}-table-cell-fix-right,
        & .${PROJECT_NAME}-table-thead > tr > th.${PROJECT_NAME}-table-cell-fix-right-first,
        & .${PROJECT_NAME}-table-thead > tr > th.${PROJECT_NAME}-table-cell-fix-right-last,
        & .${PROJECT_NAME}-table-thead > tr > th.${PROJECT_NAME}-table-cell-fix-left,
        & .${PROJECT_NAME}-table-thead > tr > th.${PROJECT_NAME}-table-cell-fix-left-first,
        & .${PROJECT_NAME}-table-thead > tr > th.${PROJECT_NAME}-table-cell-fix-left-last`]: {
      zIndex: 210,
    },

    /* 禁止非固定列内容溢出到固定列区域 */
    [`& .${PROJECT_NAME}-table-tbody > tr > td:not(.${PROJECT_NAME}-table-cell-fix-right):not(.${PROJECT_NAME}-table-cell-fix-right-first):not(.${PROJECT_NAME}-table-cell-fix-right-last):not(.${PROJECT_NAME}-table-cell-fix-left):not(.${PROJECT_NAME}-table-cell-fix-left-first):not(.${PROJECT_NAME}-table-cell-fix-left-last)`]: {
      overflow: 'hidden',
    },
  },
  compactPagination: {
    padding: '0 !important',
  },
  /** 分页贴在主内容区底部：flex 占位 + sticky 防止外层滚动时飘走 */
  paginationBar: {
    flexShrink: 0,
    width: '100%',
    padding: '10px 0 0',
    background: '#fff',
    borderTop: '1px solid #f0f0f0',
    position: 'sticky',
    bottom: 0,
    zIndex: 6,
  },
}));

const TestCaseTable: React.FC<TestCaseTableProps> = ({
  data,
  total,
  pageSize,
  current,
  onChangePage,
  refresh,
  testSuites,
  selectedTestObj,
  refreshTestSuites,
  isDrawerVisible,
  onToggleDrawer,
  selectedTestSuiteId,
  suiteOptions = [],
  editTestSuite = null,
  // onOpenSettingsDrawer,
  // showWarningIcon = false,
  onDataUpdate,
  selectedVersion = 'all',
  selectedMapType,
  onVersionChange,
  onMapTypeChange,
  onRefreshAll, // 新增：接收刷新回调
  onSortChange
}) => {
  const { styles } = useStyle();
  const [localData, setLocalData] = useState<TestCase[]>(data); // 本地数据状态
  const [isCopyModalVisible, setIsCopyModalVisible] = useState(false);
  const [isMoveModalVisible, setIsMoveModalVisible] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [form] = Form.useForm();
  const [isBaseOpen, setIsBaseOpen] = useState(true);
  const [formValues, setFormValues] = useState<Partial<TestSuite>>({});
  const [initialFormValues, setInitialFormValues] = useState<Partial<TestSuite>>({});
  const [isBatchModalVisible, setIsBatchModalVisible] = useState(false);
  const [batchFormValues, setBatchFormValues] = useState({
    optionType: 'select',
    libraryId: '',
    newLibraryName: '',
    description: ''
  });
  const [bottomDrawerVisible, setBottomDrawerVisible] = useState(false);
  const [bottomDrawerTitle, setBottomDrawerTitle] = useState('');
  const [bottomDrawerContent, setBottomDrawerContent] = useState('');
  const [isTagNameDrawerVisible, setIsTagNameDrawerVisible] = useState(false);
  const [tagName, setTagName] = useState('');
  const [isCreateModalVisible, setIsCreateModalVisible] = useState(false);
  const [isUpdateModalVisible, setIsUpdateModalVisible] = useState(false);
  // 新增：详情数据状态
  const [breakingChangeDetail, setBreakingChangeDetail] = useState<any>(null);
  const [testCaseList, setTestCaseList] = useState<TestCase[]>([]);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);

  // 执行过程弹框
  const [confirmModalVisible, setConfirmModalVisible] = useState(false);
  const [selectedTestCase, setSelectedTestCase] = useState<TestCase | null>(null);

  // 同步props.data到localData
  useEffect(() => {
    setLocalData(data);
  }, [data]);
  const [recordId] = useState('');
  const [statisticsKey, setStatisticsKey] = useState(0);
  const [currentBreakingChangeId, setCurrentBreakingChangeId] = useState<string | null>(null);

  const tableViewportRef = useRef<HTMLDivElement>(null);
  const [tableBodyScrollY, setTableBodyScrollY] = useState<number>(() =>
    typeof window !== 'undefined' ? Math.max(160, window.innerHeight - 440) : 360
  );

  const measureTableBodyScroll = useCallback(() => {
    const vp = tableViewportRef.current;
    if (!vp) return;
    const tableRoot = vp.querySelector<HTMLElement>(`.${PROJECT_NAME}-table`);
    if (!tableRoot) return;
    const titleEl = tableRoot.querySelector<HTMLElement>(`.${PROJECT_NAME}-table-title`);
    const theadEl = tableRoot.querySelector<HTMLElement>(`.${PROJECT_NAME}-table-thead`);
    const chrome = (titleEl?.offsetHeight ?? 0) + (theadEl?.offsetHeight ?? 0) + 12;
    const y = Math.floor(vp.clientHeight - chrome);
    setTableBodyScrollY(Math.max(120, y));
  }, []);

  useLayoutEffect(() => {
    const vp = tableViewportRef.current;
    if (!vp) return undefined;
    const schedule = () => requestAnimationFrame(() => measureTableBodyScroll());
    schedule();
    const ro = new ResizeObserver(() => schedule());
    ro.observe(vp);
    window.addEventListener('resize', schedule);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', schedule);
    };
  }, [measureTableBodyScroll, data.length, selectedVersion, selectedTestObj?.name, statisticsKey]);

  // 打开抽屉时设置 record 的 tag
  // const openDrawer = (record: any) => {
  //   setTagName(record.Tag);
  //   setRecordId(record.Id);
  //   setIsTagNameDrawerVisible(true);
  // };

  const handleCreateOrUpdateTest = async () => {
    try {
      const response: any = await createOrUpdateTest({
        id: recordId,
        tag: tagName,
      });
      console.log("response", response);
      // 修复未使用response的问题
      if (response?.data.Tag === 1) {
        message.success('Updated successfully');
        refresh?.();
        setIsTagNameDrawerVisible(false);
      } else {
        throw new Error('Failed to create or update test case');
      }
    } catch (error) {

    }
  };

  // 控制标签抽屉的显示和隐藏
  const toggleTagNameDrawer = (visible: boolean) => {
    setIsTagNameDrawerVisible(visible);
  };

  // Role-permission handling (spec: role-permission-handling-and-case-dualization
  // Task 5.1): confirm a medium-confidence privileged case — ConfirmRoleHandle
  // sets RoleHandleDetail=confirmed and reuses the existing enqueue mechanism
  // (backend Task 2.2). Returning a promise lets Popconfirm show ok-button loading.
  const handleConfirmRoleHandle = async (record: TestCase) => {
    const caseId = record.Id ?? record.id;
    if (!caseId) {
      message.error('Missing case id');
      return;
    }
    try {
      await confirmRoleHandle(caseId);
      message.success('Confirmed & enqueued');
      refresh?.();
    } catch (error: any) {
      message.error(error?.message || 'Confirm failed');
    }
  };

  // 定义内联样式对象
  // 使用React.CSSProperties类型来确保类型安全
  const inlineStyles = {
    bottomDrawer: {
      position: 'fixed' as const,
      bottom: '-50px',
      left: '50%',
      right: '50%',
      zIndex: 19999,
      background: 'white',
      boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)',
      borderRadius: '12px 12px 0 0',
      transition: 'all 0.3s ease-out',
      transform: 'translate(-50%, -50%) scale(0.5)',
      opacity: 0,
      width: '65%',
      minHeight: '350px',
      maxHeight: '600px',
      overflow: 'hidden' as const,
      display: 'flex' as const,
      flexDirection: 'column' as const,
      visibility: 'hidden' as const,
    },

    bottomDrawerOpen: {
      transform: 'translate(-50%, -50%) scale(1)',
      opacity: 1,
      visibility: 'visible' as const
    },
    bottomDrawerHeader: {
      display: 'flex' as const,
      justifyContent: 'space-between' as const,
      alignItems: 'center' as const,
      padding: '16px 24px',
      background: '#f0f2f5',
      borderBottom: '1px solid #e8e8e8',
      fontSize: '22px',
      fontWeight: 600
    },
    bottomDrawerCloseBtn: {
      cursor: 'pointer' as const,
      color: '#999',
      fontSize: '20px',
      transition: 'color 0.2s',
      '&:hover': {
        color: '#333'
      }
    },
    bottomDrawerContent: {
      flex: 1,
      overflow: 'auto' as const,
      padding: '24px',
      background: 'white',
      fontSize: '16px',
      whiteSpace: 'pre-wrap' as const,
      wordWrap: 'break-word' as const,
      lineHeight: 1.8,
      p: { margin: '12px 0' },
      ul: { paddingLeft: '24px', margin: '12px 0' },
      ol: { paddingLeft: '24px', margin: '12px 0' },
      li: { margin: '8px 0' },
      pre: {
        background: '#f5f5f5',
        padding: '12px',
        borderRadius: '4px',
        overflow: 'auto' as const,
        margin: '12px 0'
      },
      code: {
        fontFamily: "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace",
        background: '#f5f5f5',
        padding: '2px 6px',
        borderRadius: '4px',
        fontSize: '14px'
      }
    }
  };

  // 处理文本内容中的换行符
  const formatTextWithLineBreaks = (text: string) => {
    return text.replace(/\n/g, '<br>');
  };

  // 打开详细内容的底部弹框
  const openDetailBottomDrawer = (title: string, content: string) => {
    setBottomDrawerTitle(title);
    setBottomDrawerContent(formatTextWithLineBreaks(content || ''));
    setBottomDrawerVisible(true);
  };

  // 当父组件传递的isDrawerVisible变化时更新本地状态
  useEffect(() => {
    if (isDrawerVisible && selectedTestObj) {
      const initialValues = {
        name: selectedTestObj.name || '',
        description: selectedTestObj.description || ''
      };
      form.setFieldsValue(initialValues);
      setFormValues(initialValues);
      setInitialFormValues(initialValues);
    }
  }, [isDrawerVisible, selectedTestObj, form, selectedTestSuiteId]);

  useEffect(() => {
    if (editTestSuite) {
      console.log('Currently edited test suite:', editTestSuite);
    }
  }, [editTestSuite]);

  const copyOptions = testSuites.map(suite => ({
    value: suite.id,
    label: `${suite.name}`,
  }));

  const moveOptions = testSuites.map(suite => ({
    value: suite.id,
    label: `${suite.name}`,
  }));

  const batchOptions = suiteOptions.length > 0
    ? suiteOptions
    : testSuites.map(suite => ({
      value: suite.id,
      label: `${suite.name}`,
    }));

  // 拷贝 确定功能
  const handleCopyConfirm = async (selectedSuiteId: string) => {
    if (selectedIds.length === 0) {
      message.warning('Please select test cases to copy');
      return;
    }

    try {
      const res = await copyLibraryTable({
        LibraryTestCaseId: selectedIds[0],
        LibraryId: selectedSuiteId,
      });

      if (res?.status !== 200) {
        throw new Error(res.data.message || 'Copy failed');
      }
      message.success('Copied successfully');
      setIsCopyModalVisible(false);
      refresh?.();
      setSelectedRowKeys([]);
      setSelectedIds([]);
    } catch (error: any) {
      message.error(error.message || 'Copy failed. Please retry');
      console.error(error);
    }
  };

  // 移动功能
  const handleMoveConfirm = async (selectedSuiteId: string) => {
    if (selectedIds.length === 0) {
      message.warning('Please select test cases to move');
      return;
    }

    try {
      const res = await moveLibraryTable({
        LibraryTestCaseId: selectedIds[0],
        LibraryId: selectedSuiteId,
      });

      if (res?.status !== 200) {
        throw new Error(res.data.message || 'Move failed');
      }
      message.success('Moved successfully');
      setIsMoveModalVisible(false);
      refresh?.();
      setSelectedRowKeys([]);
      setSelectedIds([]);
    } catch (error: any) {
      message.error(error.message || 'Move failed. Please retry');
      console.error(error);
    }
  };


  // 批量添加到测试套件
  const handleBatchAddToSuite = async (values: any) => {
    if (selectedIds.length === 0) {
      message.warning('Please select test cases to add');
      return;
    }

    try {
      let targetSuiteId;

      if (values.optionType === 'select') {
        if (!values.libraryId) {
          message.warning('Please select a test suite');
          return;
        }
        targetSuiteId = values.libraryId;
      } else {
        if (!values.newLibraryName) {
          message.warning('Please enter a new test suite name');
          return;
        }

        const createRes = await suiteCreate({
          name: values.newLibraryName,
          role: '',  // P-Fix-DoubleRole: Suite Role field removed; suite created without role
          projectId: getSelectedProject()
        });

        if (createRes?.data.Tag !== 1) {
          throw new Error(createRes?.data.message || 'Failed to create test suite');
        }

        targetSuiteId = createRes.data.Data;
        message.success('Test suite created successfully');
      }

      const res = await addTestCaseToSuiteFromLibrary({
        testCaseIds: selectedIds,
        targetsuiteId: [targetSuiteId],
        roleId: values.caseRole || ''
      });

      if (res?.data.Tag !== 1) {
        throw new Error(res.data.message || 'Failed to add test cases');
      }

      message.success('Operation succeeded');
      setIsBatchModalVisible(false);
      setSelectedIds([]);
      setSelectedRowKeys([]);
      refresh?.();
      refreshTestSuites?.();
    } catch (error: any) {
      message.error(error.message || 'Operation failed. Please retry');
      console.error(error);
    }
  };

  // 动态生成批量操作表单字段
  const getBatchFormFields = (): BatchFieldConfig[] => {
    // Case Role field — shown in both Select and Create modes.
    // Backend API AddTestCaseToSuiteFromLibraryInput.RoleId updates each
    // test case's RoleId when adding to suite (P-Fix-BatchRole 2026-07-26).
    const caseRoleField: BatchFieldConfig = {
      name: "caseRole",
      label: "Case Role",
      type: "select",
      placeholder: "Select a role to apply to all selected cases",
      options: [
        { value: "admin", label: "Admin" },
        { value: "SuperAdmin", label: "SuperAdmin" },
        { value: "user", label: "User" },
        { value: "guest", label: "Guest" },
        { value: "manager", label: "Manager" },
        { value: "Crowd", label: "Crowd" },
        { value: "Recruiter", label: "Recruiter" }
      ]
    };

    const baseFields: BatchFieldConfig[] = [
      {
        name: "optionType",
        label: "Select or Create",
        type: "radio",
        placeholder: "Please choose or create a library",
        rules: [{ required: true, message: "Please choose an option" }],
        options: [
          { label: "Select a suite", value: "select" },
          { label: "Create a suite", value: "create" }
        ],
        customRender: (
          <div style={{ display: 'flex', gap: '24px', padding: '8px 0' }}>
            <label style={{ display: 'flex', alignItems: 'center' }}>
              <input
                type="radio"
                name="optionType"
                value="select"
                checked={batchFormValues.optionType === 'select'}
                onChange={() => setBatchFormValues({
                  ...batchFormValues,
                  optionType: 'select',
                  newLibraryName: ''
                })}
                style={{ marginRight: '8px' }}
              />
              Select a suite
            </label>
            <label style={{ display: 'flex', alignItems: 'center' }}>
              <input
                type="radio"
                name="optionType"
                value="create"
                checked={batchFormValues.optionType === 'create'}
                onChange={() => setBatchFormValues({
                  ...batchFormValues,
                  optionType: 'create',
                  libraryId: ''
                })}
                style={{ marginRight: '8px' }}
              />
              Create a suite
            </label>
          </div>
        )
      }
    ];

    if (batchFormValues.optionType === 'select') {
      return [
        ...baseFields,
        caseRoleField,
        {
          name: "libraryId",
          label: "Test Case Suite",
          type: "select",
          placeholder: "Please select a Suite",
          rules: [{ required: true, message: "Please select a Suite" }],
          options: batchOptions
        }
      ];
    } else {
      // P-Fix-DoubleRole: Removed "Suite Role" field — it confused users who
      // thought they were entering Case Role twice. Suite is created without
      // a role; Case Role (below) is the only role input.
      return [
        ...baseFields,
        {
          name: "newLibraryName",
          label: "Test Case Suite Name",
          type: "text",
          placeholder: "Please enter a library name. eg: xxx Test Cases V1",
          rules: [{ required: true, message: "Please enter a library name" }]
        },
        caseRoleField
      ];
    }
  };

  // 排序函数：按字符串排序
  // const stringSorter = (a: TestCase, b: TestCase, field: keyof TestCase) => {
  //   const valueA = a[field] || '';
  //   const valueB = b[field] || '';
  //   return String(valueA).localeCompare(String(valueB));
  // };

  // 排序函数：按数字排序
  // const numberSorter = (a: TestCase, b: TestCase, field: keyof TestCase) => {
  //   const valueA = a[field] || 0;
  //   const valueB = b[field] || 0;
  //   return Number(valueA) - Number(valueB);
  // };

  const columns = [
    {
      title: 'Test Case ID',
      dataIndex: 'TestId',
      key: 'TestId',
      width: 250,
      sorter: true,
      sortDirections: ['ascend', 'descend'] as Array<'ascend' | 'descend'>,
    },
    // {
    //   title: 'Tag',
    //   dataIndex: 'Tag',
    //   key: 'Tag',
    //   width: 150,
    //   render: (text: string, record: TestCase) => (
    //      <div>
    //       <div 
    //         style={{
    //           minHeight: '32px',
    //           lineHeight: '20px',
    //           background: '#F4F4F4',
    //           width: '100px',
    //           padding:'0 8px',
    //           borderRadius: '13px',
    //           color: text ? '#000' : ' #989898',
    //           cursor: 'pointer',
    //           fontSize: '12px',
    //           display:'flex',
    //           alignItems:'center',
    //         }}
    //         onClick={() => openDrawer(record)}>
    //         <img src={setting} alt="" width='13' height='13' style={{marginRight: '5px'}}/>
    //         {text || 'Add tag'}</div>
    //     </div>
    //   )
    // },
    {
      title: 'Associate test suite',
      dataIndex: 'AssociateTestSuite',
      key: 'AssociateTestSuite',
      width: 250,
      sorter: true,
      sortDirections: ['ascend', 'descend'] as Array<'ascend' | 'descend'>,
    },
    {
      title: 'Test Case Name',
      dataIndex: 'TestName',
      key: 'TestName',
      width: 250,
      sorter: true,
      sortDirections: ['ascend', 'descend'] as Array<'ascend' | 'descend'>,
    },
    {
      title: 'Test Steps',
      dataIndex: 'TestCaseDetail',
      key: 'TestCaseDetail',
      width: 250,
      sorter: true,
      sortDirections: ['ascend', 'descend'] as Array<'ascend' | 'descend'>,
      render: (text: string, record: TestCase) => (
        <div>
          <div
            style={{
              display: '-webkit-box',
              WebkitBoxOrient: 'vertical',
              WebkitLineClamp: 3,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              cursor: 'pointer',
              position: 'relative'
            }}
            dangerouslySetInnerHTML={{ __html: text || '' }} />
          <Button
            type="link"
            className='moreBtn'
            icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
            onClick={() => openDetailBottomDrawer(`${record.TestCaseDetail}`, `Test Steps - ${record.TestName}`)}
          />
        </div>
      ),
    },
    // {
    //   title: 'Expected Results',
    //   dataIndex: 'ExpectedResult',
    //   key: 'ExpectedResult',
    //   width: 250,
    //   render: (text: string, record: TestCase) => (
    //     <div>
    //       <div
    //         style={{
    //           display: '-webkit-box',
    //           WebkitBoxOrient: 'vertical',
    //           WebkitLineClamp: 3,
    //           overflow: 'hidden',
    //           textOverflow: 'ellipsis',
    //           cursor: 'pointer',
    //           position: 'relative'
    //         }}
    //         dangerouslySetInnerHTML={{ __html: text || '' }} />
    //       <Button
    //         type="link"
    //         className='moreBtn'
    //         icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
    //         onClick={() => openDetailBottomDrawer(`${record.ExpectedResult}`, `Expected Results - ${record.TestName}`)}
    //       />
    //     </div>
    //   ),
    // },
    // {
    //   title: 'Actual Results',
    //   dataIndex: 'ActualResult',
    //   key: 'ActualResult',
    //   width: 250,
    // },
    {
      title: 'Test Phase',
      dataIndex: 'TestPhase',
      key: 'TestPhase',
      width: 200,
      sorter: true,
      sortDirections: ['ascend', 'descend'] as Array<'ascend' | 'descend'>,
      render: (testPhase: string, record: TestCase) => {
        const testPhaseOptions = [
          { value: 'Unit Testing', label: 'Unit Testing', color: '#5ED895' },
          { value: 'Integration Testing', label: 'Integration Testing', color: '#F7CD5A' },
          { value: 'System Testing', label: 'System Testing', color: '#B5D15F' },
          { value: 'Acceptance Testing', label: 'Acceptance Testing', color: '#5CC4ED' }
        ];
        // 将字符串转换为数组（如果是逗号分隔的字符串）
        const testPhaseArray = testPhase ? testPhase.split(',').map(item => item.trim()) : [];

        // 检查是否有不在选项中的值
        const hasUnknownValues = testPhaseArray.some(phase =>
          !testPhaseOptions.find(option => option.value === phase)
        );

        // 如果有值但不在选项中，显示为文本
        if (testPhase && hasUnknownValues) {
          return <span style={{ color: '#999' }}>{testPhase}</span>;
        }

        return (
          <Select
            mode="multiple"
            value={testPhaseArray}
            placeholder="Select Test Phase"
            style={{ width: '100%' }}
            allowClear
            onChange={(values: string[]) => {
              // 将数组转换为逗号分隔的字符串
              const stringValue = values.join(', ');

              // 更新本地数据
              const updatedData = localData.map(item => {
                const itemId = item.Id || item.id;
                const recordId = record.Id || record.id;

                if (itemId === recordId) {
                  return { ...item, TestPhase: stringValue };
                }
                return item;
              });

              // 更新本地状态
              setLocalData(updatedData);
              console.log('updatedData', updatedData);

              // 通知父组件数据已更新，只传递被修改的测试用例
              if (onDataUpdate) {
                const updatedTestCase = { ...record, TestPhase: stringValue };
                onDataUpdate([updatedTestCase]);
              }
            }}
          >
            {testPhaseOptions.map(option => (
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
      width: 250,
    },
    {
      title: 'Priority',
      dataIndex: 'Priority',
      key: 'Priority',
      width: 250,
      sorter: true,
      sortDirections: ['ascend', 'descend'] as Array<'ascend' | 'descend'>,
    },
    {
      title: 'Role',
      dataIndex: 'Role',
      key: 'Role',
      width: 200,
    },
    {
      // Versioned UI-drift triage: per-case verdict tag. Hovering reveals the
      // verdict baseline version + the matched changed-element detail
      // (UiDriftDetail) so the verdict's version pair is traceable inline
      // (same Tooltip pattern as the Suite page UI Drift column).
      title: 'UI Drift',
      dataIndex: 'UiDriftStatus',
      key: 'UiDriftStatus',
      width: 120,
      render: (_: string, record: TestCase) => {
        // Read-side mapping of legacy "clean" → unchanged; the legacy "drifted"
        // mask-source verdict keeps its own purple tag so legacy recovery rows
        // stay distinguishable from the versioned changed verdict.
        const raw = (record.UiDriftStatus || 'not_checked').toLowerCase();
        const status = raw === 'clean' ? 'unchanged' : raw;
        const version = record.DriftBaselineVersion || '';
        if (status !== 'changed' && status !== 'unchanged' && status !== 'drifted') {
          return <Tag>Not Checked</Tag>;
        }
        const tooltipTitle = (
          <div>
            <div>Drift verdict version: {version || 'N/A'}</div>
            {record.UiDriftDetail && (
              <div style={{ maxWidth: 320, whiteSpace: 'pre-wrap', marginTop: 4 }}>
                {record.UiDriftDetail}
              </div>
            )}
          </div>
        );
        return (
          <Tooltip title={tooltipTitle}>
            {status === 'changed' ? (
              <Tag color="gold">Changed</Tag>
            ) : status === 'drifted' ? (
              <Tag color="purple">Legacy Drift</Tag>
            ) : (
              <Tag color="green">Unchanged</Tag>
            )}
          </Tooltip>
        );
      },
    },
    {
      // Drift reason (spec: user feedback 2026-09-14): visible per-case reason
      // text (UiDriftDetail, e.g. "Button ... no longer present") instead of
      // hover-only tooltip. Single line with ellipsis; hover reveals the full
      // reason. Empty for not-checked / unchanged cases → em dash.
      title: 'Drift Reason',
      dataIndex: 'UiDriftDetail',
      key: 'UiDriftDetail',
      width: 240,
      render: (_: string, record: TestCase) => {
        const detail = (record.UiDriftDetail || '').trim();
        if (!detail) {
          return <span style={{ color: '#c0c4cc' }}>—</span>;
        }
        return (
          <Tooltip title={<div style={{ maxWidth: 380, whiteSpace: 'pre-wrap' }}>{detail}</div>}>
            <span
              style={{
                display: 'inline-block',
                maxWidth: 220,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                verticalAlign: 'bottom',
              }}
            >
              {detail}
            </span>
          </Tooltip>
        );
      },
    },
    {
      // Role-permission handling (spec: role-permission-handling-and-case-dualization
      // Task 5.1): wall=yellow / privileged=blue / needs_human=gray tag. The tooltip
      // reveals the forensic role + source-code evidence (RoleHandleDetail).
      // Medium-confidence privileged cases (detail empty or containing "pending")
      // show a "待确认" chip → Popconfirm → ConfirmRoleHandle → refresh.
      title: 'Role Handling',
      dataIndex: 'RoleHandleStatus',
      key: 'RoleHandleStatus',
      width: 170,
      render: (_: string, record: TestCase) => {
        const status = (record.RoleHandleStatus || '').toLowerCase();
        if (!status) {
          return <span style={{ color: '#c0c4cc' }}>—</span>;
        }
        const detail = (record.RoleHandleDetail || '').trim();
        const tooltipTitle = (
          <div style={{ maxWidth: 360 }}>
            <div style={{ whiteSpace: 'pre-wrap' }}>
              {detail || 'No forensic detail'}
            </div>
          </div>
        );
        const statusTag
          = status === 'role_wall' ? <Tag color="gold">Wall</Tag>
          : status === 'role_privileged' ? <Tag color="blue">Privileged</Tag>
          : <Tag>Needs Human</Tag>;
        const detailLower = detail.toLowerCase();
        const needConfirm = status === 'role_privileged' && (!detail || detailLower.includes('pending'));
        return (
          <Space size={4} wrap>
            <Tooltip title={tooltipTitle}>
              <span>{statusTag}</span>
            </Tooltip>
            {needConfirm && (
              <Popconfirm
                title="Confirm the triaged role for this case and enqueue a re-run?"
                description="Confirm the triaged role and enqueue for re-run"
                okText="Confirm"
                cancelText="Cancel"
                onConfirm={() => handleConfirmRoleHandle(record)}
              >
                <Tag color="orange" style={{ cursor: 'pointer' }}>Pending</Tag>
              </Popconfirm>
            )}
          </Space>
        );
      },
    },
    // {
    //   title: 'Preconditions',
    //   dataIndex: 'Preconditions',
    //   key: 'Preconditions',
    //   width: 250,
    //   render: (text: string, record: TestCase) => (
    //     <div>
    //       <div
    //         style={{
    //           display: '-webkit-box',
    //           WebkitBoxOrient: 'vertical',
    //           WebkitLineClamp: 3,
    //           overflow: 'hidden',
    //           textOverflow: 'ellipsis',
    //           cursor: 'pointer',
    //           position: 'relative'
    //         }}
    //         dangerouslySetInnerHTML={{ __html: text || '' }} />
    //       <Button
    //         type="link"
    //         className='moreBtn'
    //         icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
    //         onClick={() => openDetailBottomDrawer(`${record.TestCaseDetail}`, `Preconditions - ${record.TestName}`)}
    //       />
    //     </div>
    //   ),
    // },
    // {
    //   title: 'Test Date',
    //   dataIndex: 'BaseCreateTime',
    //   key: 'BaseCreateTime',
    //   width: 250,
    // },
    {
      title: 'Operation',
      key: 'operation',
      fixed: 'right' as const,
      width: 220,
      render: (_: any, record: TestCase) => {
        // 根据状态显示不同的状态标签
        const getStatusDisplay = (status: string) => {
          let statusText = status;
          let statusColor = '#52c41a'; // 默认绿色
          let bgColor = '#E3EFDC';
          if (status === 'New create') {
            bgColor = '#E3EFDC';
            statusColor = '#52c41a'; // 绿色
          } else if (status === 'Update') {
            bgColor = '#EAF1FC';
            statusColor = '#1890ff'; // 蓝色
          } else if (status === 'Delete') {
            bgColor = '#FBE7E5';
            statusColor = '#ff4d4f'; // 红色
          }

          return (
            <div style={{
              backgroundColor: bgColor,
              height: '20px',
              lineHeight: '20px',
              padding: '0 6px',
              color: statusColor,
              fontSize: '12px',
              fontWeight: '500',
              position: 'absolute',
              top: 0,
              right: 15
            }}>
              {statusText}
            </div>
          );
        };

        return (
          <div>
            {/* 状态显示 */}
            {record.MapType === 1 && getStatusDisplay('New create')}
            {record.MapType === 0 && getStatusDisplay('Update')}
            {record.MapType === 2 && getStatusDisplay('Delete')}

            {/* 操作按钮 */}
            <div>
              <span style={{ color: "#006BD3", cursor: 'pointer' }} onClick={() => handleAddToSuite(record)}>
                + Add to
              </span>
              <span style={{ color: "#006BD3", cursor: 'pointer', paddingLeft: '15px' }} onClick={() => handleViewOriginal(record)}>
                <ClockCircleOutlined style={{ paddingRight: '5px' }} />View original
              </span>
              {record.BrckingChangeId && record.MapType !== 4 && (
                <span style={{ color: "#006BD3", cursor: 'pointer', marginLeft: '16px' }} onClick={() => handleConfirm(record)}>
                  <RightSquareOutlined style={{ fontSize: '14px', marginRight: '4px' }} />
                  confirm
                </span>
              )}
            </div>
          </div>
        );
      },
    },
  ];

  // 行内操作按钮
  const handleAddToSuite = (record: TestCase) => {
    const id = record.Id || record.id;
    if (id) {
      setSelectedIds([id]);
      setSelectedRowKeys([id]);
      setIsBatchModalVisible(true);
    }
  };


  // 行内handleViewOriginal操作按钮
  const handleViewOriginal = (record: TestCase) => {
    const id = record.Id || record.id;
    if (id) {
      setSelectedTestCase(record);
      setConfirmModalVisible(true);
    }
  };

  // 获取 Breaking Change 详情
  const fetchBreakingChangeDetail = async (breakingChangeId: string, _Id?: string, _MapType?: string | number | null) => {
    if (!breakingChangeId) {
      message.error('Breaking Change ID cannot be empty');
      return;
    }

    setLoadingDetail(true);
    try {
      const response = await getTestCaseByBreakingChangeId({
        breakingChangeId,
        testcaseid: _Id,
        type: _MapType,
      });

      const data = response?.data?.Data;
      if (!data) {
        message.error('No valid data received');
        setBreakingChangeDetail(null);
        setTestCaseList([]);
        return;
      }

      const breakingChangeResponse = data.BreakingChange;
      if (!breakingChangeResponse) {
        message.error('BreakingChange data missing');
        return;
      }

      console.log("==type", _MapType)

      // ✅ 修正：只有非新增（MapType ≠ 1）才包含 Effect
      const shouldIncludeEffect = _MapType !== 1 && _MapType !== '1';

      const baseData = breakingChangeResponse || {};
      const fullBreakingChangeData = {
        ...baseData,
        ...(shouldIncludeEffect && breakingChangeResponse.Effect !== undefined
          ? { Effect: breakingChangeResponse.Effect }
          : {}),
      };

      console.log('fullBreakingChangeData:', fullBreakingChangeData);

      setBreakingChangeDetail(fullBreakingChangeData);
      setTestCaseList(data.TestCaseList || []);
      setCurrentBreakingChangeId(breakingChangeResponse.Id);
    } catch (error) {
      console.error('main table failed to fetch Breaking Change detail:', error);
      message.error('Failed to fetch details. Please retry');
    } finally {
      setLoadingDetail(false);
    }
  };

  // 处理确认按钮点击
  const handleConfirm = async (record: TestCase) => {
    console.log('handleConfirm', record);
    // setSelectedTestCase(record);
    // record.BrckingChangeId="905838207441051648";
    // 获取 Breaking Change 详情
    if (record.BrckingChangeId) {
      await fetchBreakingChangeDetail(record.BrckingChangeId, record.Id, record.MapType);
    }
    // setIsUpdateModalVisible(true);

    // 根据状态弹出不同的模态框
    switch (record.MapType) {
      case 0:
        setIsUpdateModalVisible(true);
        break;
      case 1:
        setIsCreateModalVisible(true);
        break;
      case 2:
        setIsUpdateModalVisible(true);
        break;
    }
  };

  // 处理创建模态框的取消操作
  const handleCreateModalCancel = () => {
    setIsCreateModalVisible(false);
    setCurrentBreakingChangeId(null);
    // setSelectedTestCase(null);
  };

  // 处理更新模态框的取消操作
  const handleUpdateModalCancel = () => {
    setIsUpdateModalVisible(false);
    setCurrentBreakingChangeId(null);
    // setSelectedTestCase(null);
  };

  // 处理删除模态框的确认操作
  // const handleDeleteModalOk = () => {
  //   message.success('删除确认成功');
  //   setIsDeleteModalVisible(false);
  //   setSelectedTestCase(null);
  // };

  // // 处理删除模态框的取消操作
  // const handleDeleteModalCancel = () => {
  //   setIsDeleteModalVisible(false);
  //   setSelectedTestCase(null);
  // };

  // 处理保存草稿
  const handleSaveDraft = async (draftData: any[]) => {
    try {
      console.log('MainTable received draft data:', draftData);

      const response = await TestCaseSaveDraft(draftData);

      if (response.data) {
        // 只有当 Tag = 1 时才表示成功
        if (response.data.Tag === 1) {
          message.success('Saved');
          // 可以选择关闭模态框或执行其他操作
          // setIsCreateModalVisible(false);
        } else {
          // Tag 不等于 1 时显示错误信息
          const errorMessage = response.data.Message || 'Failed to save draft';
          console.error('Failed to save draft:', response.data);
          message.error(errorMessage);
        }
      } else {
        message.error('Failed to save draft. Please retry');
      }
    } catch (error) {
      console.error('Failed to save draft:', error);
      message.error('Failed to save draft. Please retry');
    }
  };

  // 处理过程弹框关闭处理
  const handleConfirmModalClose = () => {
    setConfirmModalVisible(false);

  };


  // 处理过程弹框提交处理
  const handleConfirmModalSubmit = (data: any) => {
    console.log('ConfirmModal submitted data:', data);
    // 这里可以处理提交数据的逻辑

  };

  // 处理 Apply
  const handleApply = async (applyData: any[]) => {
    try {
      console.log('MainTable received Apply data:', applyData);
      const enrichedApplyData = applyData.map(item => ({
        ...item,
        breakingId: currentBreakingChangeId, // 来自状态
      }));

      const response = await TestCaseApply(enrichedApplyData);

      if (response.data) {
        if (response.data.Tag === 1) {
          message.success('Saved');

          // 关闭模态框
          setIsCreateModalVisible(false);
          setIsUpdateModalVisible(false);

          if (refresh) {
            console.log('Calling refresh to reload table data');
            refresh();
          }

          if (onRefreshAll) {
            console.log('Calling onRefreshAll to refresh all data');
            onRefreshAll();
          }

          // 方案2：强制刷新 StatisticsInfo 组件
          console.log('Force refresh StatisticsInfo component');
          setStatisticsKey(prev => prev + 1);

          // 清空选择
          setSelectedIds([]);
          setSelectedRowKeys([]);

        } else {
          const errorMessage = response.data.Message || 'Apply failed';
          message.error(errorMessage);
        }
      } else {
        message.error('Apply failed. Please retry');
      }
    } catch (error) {
      console.error('Apply failed:', error);
      message.error('Apply failed. Please retry');
    }
  };

  // 多选行选择配置
  const rowSelection = {
    selectedRowKeys,
    onChange: (_selectedRowKeys: React.Key[], selectedRows: TestCase[]) => {
      const ids = selectedRows
        .map(row => row.Id || row.id)
        .filter((id): id is string => Boolean(id));

      setSelectedRowKeys(ids);
      setSelectedIds(ids);
    },
    getCheckboxProps: (record: TestCase) => ({
      disabled: record.TestName === 'Disabled User',
    }),
  };

  const handleDelete = () => {
    if (selectedIds.length === 0) {
      message.warning('Please select test cases to delete');
      return;
    }

    // if (selectedIds.length > 1) {
    //   message.warning('请选择单个测试用例');
    //   return;
    // }

    setIsModalOpen(true);
  };


  // 批量导出
  const handleExport = async () => {
    try {
      // 如果没有选中测试套件，提示用户
      if (!selectedTestSuiteId) {
        message.warning('Please select a test suite first');
        return;
      }

      message.loading({ content: 'Exporting data...', key: 'export' });

      // 构建导出请求参数
      const exportParams = {
        pageSize: 999, // 导出时使用较大的分页大小
        pageIndex: 1,
        sort: "id",
        sortType: "desc",
        totalCount: 0,
        testCaseIds: [],
        projectId: getSelectedProject(),
        suiteId: "",
        testId: "",
        libraryId: selectedTestSuiteId === 'all' ? '' : selectedTestSuiteId,
        testCaseName: "",
        module: "",
        priority: "",
        status: "",
        testDateStart: "",
        testDateEnd: "",
        runStatus: [],
        version: selectedVersion === 'all' ? '' : selectedVersion,
        mapType: selectedMapType
      };

      console.log('Export request params:', exportParams);

      // 调用导出接口
      const response = await getLibraryTable(exportParams);

      if (response.data && response.data.Data) {
        const exportData = response.data.Data;

        if (exportData.length === 0) {
          message.warning('No data to export');
          return;
        }

        // 将数据转换为Excel格式并下载
        exportToExcel(exportData);

        message.success({ content: `Export succeeded: ${exportData.length} rows exported`, key: 'export' });
      } else {
        message.warning({ content: 'No data to export', key: 'export' });
      }
    } catch (error: any) {
      console.error('Export failed:', error);
      message.error({ content: error.message || 'Export failed. Please retry', key: 'export' });
    }
  };

  // 辅助函数：导出到Excel
  const exportToExcel = (data: any[]) => {
    if (!data || data.length === 0) return;

    // 定义要导出的字段映射（中文字段名：数据字段名）
    const fieldMap = [
      { header: 'Test Case ID', key: 'TestId' },
      { header: 'Test Case Name', key: 'TestName' },
      { header: 'Associate Test Suite', key: 'AssociateTestSuite' },
      { header: 'Test Steps', key: 'TestCaseDetail' },
      { header: 'Test Phase', key: 'TestPhase' },
      { header: 'Module', key: 'Module' },
      { header: 'Priority', key: 'Priority' },
      { header: 'Role', key: 'Role' },
      { header: 'Status', key: 'Status' },
      { header: 'Expected Result', key: 'ExpectedResult' },
      { header: 'Actual Result', key: 'ActualResult' },
      { header: 'Base Version', key: 'BaseVersion' },
      { header: 'Create Time', key: 'BaseCreateTime' },
      { header: 'Modify Time', key: 'BaseModifyTime' },
      { header: 'Tag', key: 'Tag' }
    ];

    // 转换数据为Excel格式
    const excelData = data.map(item => {
      const row: any = {};
      fieldMap.forEach(field => {
        // 处理特殊字段，如果有嵌套结构
        let value = item[field.key] || '';

        // 如果是对象，尝试提取有用信息或转为字符串
        if (typeof value === 'object' && value !== null) {
          value = JSON.stringify(value);
        }

        // 清理文本中的特殊字符
        if (typeof value === 'string') {
          // 移除HTML标签，保留纯文本
          value = value.replace(/<[^>]*>/g, '');
          // 将换行符替换为空格
          value = value.replace(/\n/g, ' ').replace(/\r/g, ' ');
        }

        row[field.header] = value;
      });
      return row;
    });

    // 创建工作簿和工作表
    const wb = XLSX.utils.book_new();
    const ws = XLSX.utils.json_to_sheet(excelData);

    // 设置列宽
    const colWidths = [
      { wch: 20 }, // Test Case ID
      { wch: 30 }, // Test Case Name
      { wch: 25 }, // Associate Test Suite
      { wch: 50 }, // Test Steps
      { wch: 20 }, // Test Phase
      { wch: 15 }, // Module
      { wch: 10 }, // Priority
      { wch: 15 }, // Role
      { wch: 15 }, // Status
      { wch: 40 }, // Expected Result
      { wch: 40 }, // Actual Result
      { wch: 15 }, // Base Version
      { wch: 20 }, // Create Time
      { wch: 20 }, // Modify Time
      { wch: 15 }, // Tag
    ];
    ws['!cols'] = colWidths;

    // 将工作表添加到工作簿
    XLSX.utils.book_append_sheet(wb, ws, 'Test Cases');

    // 生成文件名（包含当前时间）
    const fileName = `test_cases_${new Date().getTime()}.xlsx`;

    // 导出Excel文件
    XLSX.writeFile(wb, fileName);
  };

  // 辅助函数：获取项目ID
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 执行删除操作
  const executeDelete = async () => {
    if (selectedIds.length === 0) {
      message.warning('Please select test cases to delete');
      setIsModalOpen(false);
      return;
    }

    // if (selectedIds.length > 1) {
    //   message.warning('仅支持删除单个测试用例');
    //   setIsModalOpen(false);
    //   return;
    // }

    try {

      const res = await deleteTestCase({ TestCaseId: selectedIds.join(",") });

      if (res.data && res.data.Tag !== 1) {
        throw new Error(res.data?.message || 'Delete failed');
      }

      message.success('Deleted successfully');
      setSelectedIds([]);
      setSelectedRowKeys([]);
      refresh?.();
      setIsModalOpen(false); // 关闭弹窗
    } catch (error: any) {
      message.error(error.message || 'Delete failed. Please retry');
      console.error(error);
      setIsModalOpen(false);
    }
  };



  // 关闭抽屉时重置表单
  const closeDrawer = () => {
    if (typeof onToggleDrawer === 'function') {
      onToggleDrawer(false);
    }

    if (initialFormValues) {
      form.setFieldsValue(initialFormValues);
      setFormValues(initialFormValues);
    }
  };

  // 表单值变化处理
  const handleFormChange = (_: any, allValues: any) => {
    setFormValues(allValues);
  };

  // 保存逻辑
  const handleSave = async () => {
    const params = {
      "id": selectedTestObj?.id || "",
      "name": formValues.name,
      "description": formValues.description,
    };

    try {
      await form.validateFields();
      const res = await createLibraryTable(params);

      if (res?.data.Tag !== 1) {
        throw new Error(res.data.message || 'Operation failed');
      }

      message.success('Operation succeeded');
      closeDrawer();
      refresh?.();
      refreshTestSuites?.();
    } catch (error) {
      console.error('Operation failed:', error);
    }
  };

  const handleCancel = () => {
    closeDrawer();
  };

  // 定义顶部操作按钮
  const topButtons = (
    <Space>
      <Button
        type="default"
        shape="round"
        icon={<FileExcelOutlined />}
        onClick={handleExport}
        style={{ backgroundColor: '#fff' }}
      >
        Export as Excel
      </Button>
      <Button
        type="default"
        shape="round"
        icon={<DeleteOutlined />}
        onClick={handleDelete}
        style={{ backgroundColor: '#fff' }}
      >
        Delete
      </Button>
      {/* <Button
        type="default"
        shape="round"
        icon={<img src={settingIcon} alt="Settings" style={{ width: 16, height: 14 }} />}
        style={{ backgroundColor: '#fff', position: 'relative' }}
        onClick={onOpenSettingsDrawer}
      >
        Cases Setting
        {showWarningIcon && (
          <span style={{
            position: 'absolute',
            top: -5,
            right: -5,
            backgroundColor: '#ff4d4f',
            color: 'white',
            borderRadius: '50%',
            width: 16,
            height: 16,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 12,
            fontWeight: 'bold'
          }}>
            !
          </span>
        )}
      </Button> */}
      <UploadButton
        type="default"
        shape="round"
        icon={<UploadOutlined />}
        style={{ backgroundColor: '#fff' }}
        onClick={() => setIsCopyModalVisible(true)}
        selectedLibraryId={selectedTestSuiteId} // 传递选中的库ID
        onRefresh={onRefreshAll} // 传递刷新回调
      >
        Upload Test Case
      </UploadButton>
      <Button
        type="primary"
        shape="round"
        icon={<PlusOutlined />}
        className={PRIMARY_CTA_GRADIENT_CLASS}
        style={primaryCtaButtonStyle}
        onClick={() => {
          setBatchFormValues({
            optionType: 'select',
            libraryId: '',
            newLibraryName: '',
            description: ''
          });
          setIsBatchModalVisible(true);
        }}
      >
        Batch add to test suite
      </Button>
    </Space>
  );

  // 根据记录状态生成行的CSS类名
  const getRowClassName = (record: TestCase): string => {
    // 基于状态的样式
    if (record.Status) {
      const status = record.Status;
      if (status === 'New create') {
        return 'status-new-create';
      } else if (status === 'Update') {
        return 'status-update';
      } else if (status === 'Delete') {
        return 'status-delete';
      }
    }
    return ''; // 默认返回空字符串
  };

  return (
    <>
      <div style={{ display: 'flex', flexDirection: 'column', height: '100%', minWidth: 0, width: '100%' }}>
        <div ref={tableViewportRef} className={styles.tableViewport}>
          <Table
            columns={columns}
            dataSource={data}
            rowKey="Id"
            pagination={false}
            scroll={{ x: 'max-content', y: tableBodyScrollY }}
            bordered
            rowSelection={rowSelection}
            className={styles.customTable}
            rowClassName={getRowClassName}
            style={{ flex: 1, background: '#fff', minHeight: 0 }}
            locale={{
              emptyText: (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description="No test cases need to be changed"
                />
              )
            }}
            title={() => (
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <Tooltip title="Library — Store and manage all test cases"><span style={{ fontSize: '18px', fontWeight: '700', height: '32px', lineHeight: '32px' }}>{selectedTestObj?.name}</span></Tooltip>
                  {topButtons}
                </div>
                {/* 新增的三个组件 */}
                <div style={{ marginTop: '16px' }}>
                  <VersionTabs
                    activeKey={selectedVersion}
                    onChange={onVersionChange}
                  />
                  <TipsInfo selectedVersion={selectedVersion} />
                  <StatisticsInfo
                    key={statisticsKey}
                    releaseVersion={selectedVersion}
                    mapType={selectedMapType}
                    onMapTypeChange={onMapTypeChange}
                    compactBelowTips
                  />
                </div>
              </div>
            )}
            onChange={(_, __, sorter) => {
              // 强制当作单列排序处理
              const singleSorter = Array.isArray(sorter) ? sorter[0] : sorter;

              if (singleSorter?.columnKey && singleSorter?.order) {
                const field = singleSorter.columnKey as string;
                const order = singleSorter.order === 'ascend' ? 'asc' : 'desc';
                onSortChange?.(field, order);
              }
            }}
          />
        </div>
        <div className={styles.paginationBar}>
          <CustomPagination
            align="end"
            current={current}
            pageSize={pageSize}
            total={total}
            onChange={onChangePage}
            className={styles.compactPagination}
          />
        </div>


      </div>


      {/* 弹窗组件 */}
      <ActionModal
        title="Copy to"
        label="BVT Test Cases Category"
        visible={isCopyModalVisible}
        onOk={handleCopyConfirm}
        onCancel={() => setIsCopyModalVisible(false)}
        confirmText="Confirm"
        options={copyOptions}
      />
      <ActionModal
        title="Move to"
        label="BVT Test Cases Category"
        visible={isMoveModalVisible}
        onOk={handleMoveConfirm}
        onCancel={() => setIsMoveModalVisible(false)}
        confirmText="Confirm"
        options={moveOptions}
      />
      <BatchActionModal
        title="Batch Add to Test Suite"
        visible={isBatchModalVisible}
        onOk={handleBatchAddToSuite}
        onCancel={() => {
          setIsBatchModalVisible(false);
          setSelectedIds([]);
          setSelectedRowKeys([]);
        }}
        confirmText="Confirm"
        fields={getBatchFormFields()}
        values={batchFormValues}
        onChange={(values) => setBatchFormValues(values as any)}
      />

      <Drawer
        title="Edit"
        placement="right"
        closable={false}
        onClose={closeDrawer}
        open={isDrawerVisible}
        width={600}
        extra={
          <Flex gap="small" align="center">
            <Button onClick={handleCancel} shape="round">
              Cancel
            </Button>
            <CommonButton
              onClick={handleSave}
              shape="round"
            >
              Save
            </CommonButton>
            <Button
              icon={<CloseOutlined />}
              onClick={closeDrawer}
              style={{
                border: 'none',
                boxShadow: 'none',
                background: 'none',
                color: 'inherit',
                fontSize: '16px',
                padding: 0,
                height: 'auto',
              }}
            />
          </Flex>
        }
      >
        <Form form={form}
          layout="vertical"
          onValuesChange={handleFormChange}
          initialValues={initialFormValues}>
          <Form.Item colon={false}>
            <div
              style={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }}
              onClick={() => setIsBaseOpen(!isBaseOpen)}
            >
              <span style={{ fontFamily: 'Source Han Sans', fontSize: '14px', fontWeight: 'bold', paddingRight: 30 }}>Base</span>
              <div style={{ flex: 1, borderBottom: '1px dashed #ccc', marginTop: 5 }}></div>
              <span
                style={{
                  marginLeft: 10,
                  color: '#595959',
                  transform: isBaseOpen ? 'rotate(180deg)' : 'rotate(0deg)',
                  transition: 'transform 0.3s ease',
                }}
              >
                <UpOutlined />
              </span>
            </div>

            {isBaseOpen && (
              <>
                <Form.Item label=""
                  name="name"
                  style={{ marginTop: 40 }}
                  rules={[{ required: true, message: 'Name cannot be empty' }]}
                  initialValue={formValues.name} >
                  <Row align="middle" gutter={8}>
                    <Col span={4}>
                      <span style={{ display: 'block', textAlign: 'left', fontFamily: 'Source Han Sans', fontSize: '14px', color: '#8D9299' }}>Name</span>
                    </Col>
                    <Col span={12}>
                      <Input value={formValues.name} />
                    </Col>
                  </Row>
                </Form.Item>

                <Form.Item label=""
                  name="description"
                  initialValue={formValues.description}
                >
                  <Row align="middle" gutter={8}>
                    <Col span={4}>
                      <span style={{ display: 'block', textAlign: 'left', fontFamily: 'Source Han Sans', fontSize: '14px', color: '#8D9299' }}>Description</span>
                    </Col>
                    <Col span={12}>
                      <Input value={formValues.description} />
                    </Col>
                  </Row>
                </Form.Item>
              </>
            )}
          </Form.Item>
        </Form>
      </Drawer>

      {/* 固定在底部的弹框 */}
      <div
        style={{
          ...inlineStyles.bottomDrawer,
          ...(bottomDrawerVisible ? inlineStyles.bottomDrawerOpen : {})
        }}
      >
        <div style={inlineStyles.bottomDrawerHeader}>
          <h3>{bottomDrawerContent}</h3>
          <CloseOutlined
            style={inlineStyles.bottomDrawerCloseBtn}
            onClick={() => setBottomDrawerVisible(false)}
          />
        </div>
        <div
          style={inlineStyles.bottomDrawerContent}
          dangerouslySetInnerHTML={{ __html: bottomDrawerTitle || '' }}
        />
      </div>

      {/* 修改标签 */}
      {isTagNameDrawerVisible && (
        <div className='tagNameDrawer' >
          <div className='tagNameTitle'>Tag Name</div>
          <div className="">
            <Input
              placeholder="please input tag name"
              value={tagName}
              onChange={(e) => setTagName(e.target.value)}
            />
          </div>
          <div className='tagFooter' >
            <div className='tagCancel' onClick={() => toggleTagNameDrawer(false)}>Cancel</div>
            <div className='tagConfirm' onClick={() => handleCreateOrUpdateTest()}>Confirm</div>
          </div>
        </div>
      )}

      {/* 创建确认弹框 */}
      <ConfirmModalCreate
        visible={isCreateModalVisible}
        onCancel={handleCreateModalCancel}
        onConfirm={handleApply}
        onSaveDraft={handleSaveDraft}
        testCases={testCaseList}
        selectedLibraryId={selectedTestSuiteId}
        breakingChangeData={breakingChangeDetail}
        apiResponseData={breakingChangeDetail && testCaseList ? { BreakingChange: breakingChangeDetail, TestCaseList: testCaseList } : null}
        loading={loadingDetail}
      />

      {/* 更新删除确认弹框 */}
      <ConfirmModalDU
        visible={isUpdateModalVisible}
        onCancel={handleUpdateModalCancel}
        onConfirm={handleApply}
        onSaveDraft={handleSaveDraft}
        testCases={testCaseList}
        breakingChangeData={breakingChangeDetail}
        apiResponseData={breakingChangeDetail && testCaseList ? { BreakingChange: breakingChangeDetail, TestCaseList: testCaseList } : null}
        loading={loadingDetail}
      />

      {/* 删除确认框 */}
      <CustomModal
        visible={isModalOpen}
        title=" Really Detele?"
        content="The selected test cases will be deteled."
        onCancel={() => setIsModalOpen(false)}
        onConfirm={executeDelete}
      />

      {/* 执行过程弹框 */}
      <DetailModal
        visible={confirmModalVisible}
        onCancel={handleConfirmModalClose}
        onConfirm={handleConfirmModalSubmit}
        onSaveDraft={handleSaveDraft}
        testCase={selectedTestCase}
        caseTempId={selectedTestCase?.CasetempId} // 传递Id作为caseTempId
        changeTitle={`View/Update: ${selectedTestCase?.TestName || ''}`}
        // 新增参数
        pageSource="main"
        originalTestCaseData={selectedTestCase || undefined}
      />


    </>
  );
};

export default TestCaseTable;