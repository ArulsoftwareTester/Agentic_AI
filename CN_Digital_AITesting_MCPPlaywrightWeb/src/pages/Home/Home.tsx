import React, { useState, useEffect, useRef } from 'react';
import styles from './index.module.less';


import TableModal from './TableModal/TableModal';
import BreakingChangesModal from './BreakingChangesModal/BreakingChangesModal';
import RecrawlModal from './RecrawlModal';
import HarnessShowcase from './HarnessShowcase';
import PipelineRunReportModal from './PipelineRunReportModal';
import { GetListJsonEnvironment, GetSiteAwareUpdateOutput, getLibraryGet, importBatchTestCase, getSuiteList, libraryCreate, importPRD, GetBatchesByProjectId, MakeSurePreProcessTestCase, SiteAwareRun, getBatchRunList, getDashboardStatistics, getDomCensusBatches } from '@/api/projectApi';
// Versioned UI-drift triage (spec: versioned-baseline-drift-triage) — Baseline Version card summary.
// Role-permission handling (spec: role-permission-handling-and-case-dualization) — Role Handling tab summary.
import { getDriftVersionSummary, getRoleHandleSummary } from '@/api/harnessService';
import { useQuery } from 'react-query';
import { message, Upload, Modal, Checkbox, Input, Tour, Tabs } from 'antd';
import { useNavigate } from 'react-router-dom';
import ActionModal from '@/components/CommonActionModal/ActionModal';
import dayjs from 'dayjs';
import { useSearchParams } from 'react-router-dom';
import type { LibraryItem } from '@/types/library';
import type { SuiteItem } from '@/types/suite';

import CustomModalProcess from '@/components/CustomModalProcess/CustomModalProcess';
import { useAppContext } from '@/context/AppContext';
import { LOCALSTORAGE_USER_INFO } from '@/constants';


type FieldConfig = {
  name: string;
  label: string;
  type: "text" | "radio" | "select" | "import";
  placeholder?: string;
  rules?: { required: boolean; message: string; }[];
  options?: { label: string; value: string }[];
  hidden?: boolean;
  customRender?: React.ReactNode;
}

// 定义后端测试用例接口
interface BackendTestCase {
  id: number;
  token: string;
  baseCreateTime: string;
  baseCreatorId: number;
  baseVersion: number;
  baseModifyTime: string;
  baseModifierId: number;
  baseIsDelete: number;
  projectId: number;
  fileUploadId: number;
  testId: string;
  testName: string;
  module: string;
  testCaseDetail: string;
  priority: number;
  status: string;
  expectedResult: string;
  mD5: string;
  isRepeated: boolean;
  libraryId: string;
}

// 定义预处理数据接口
interface PreprocessData {
  id: number;
  projectId: number;
  userName: string;
  status: number | null; // 0 = In progress, 1 = Completed, null = Grabbing
  statusDescription: string | null;
  processedCount: number;
  totalCount: number;
  uploadTime: string;
  uploadTimeStr: string;
  isApply: number; // 0 = 未应用到Library, 1 = 已应用到Library

  // 保留原有属性用于兼容性
  title?: string;
  description?: string;
  progressText?: string;
  currentCount?: number;
  date?: string;
  showLastUpdate?: boolean;
  showDropdown?: boolean;
  showRevoke?: boolean;
  fileUploadId?: number;
  libraryId?: string;
  createdAt?: string;
  updatedAt?: string;
}





const Home: React.FC = () => {
  const { user, setUser } = useAppContext();
  const [searchParams] = useSearchParams();
  const [isCopyModalVisible, setIsCopyModalVisible] = useState(false);
  // const [isPrdModalVisible, setIsPrdModalVisible] = useState(false);
  const [isImportConfirmModalOpen, setIsImportConfirmModalOpen] = useState(false);
  const [importType, setImportType] = useState<'excel' | 'prd'>('excel');
  const [importConfirmValues, setImportConfirmValues] = useState({
    optionType: 'select',
    libraryId: '',
    newLibraryName: '',
    description: ''
  });
  // const [importFileId, setImportFileId] = useState<string | null>(null);
  // const [importProjectId, setImportProjectId] = useState<string | null>(null);
  const [processModalVisible, setProcessModalVisible] = useState(false);
  // 添加选中的测试用例状态
  const [selectedTestCases, setSelectedTestCases] = useState<BackendTestCase[]>([]);
  const navigate = useNavigate();
  // 移除未使用的 refreshKey 和 setRefreshKey
  // const [refreshKey, setRefreshKey] = useState(0);
  const [projectId, setProjectId] = useState<string | null>(null);

  const [prdUploading, setPrdUploading] = useState(false);
  const [isPrdModalVisible, setIsPrdModalVisible] = useState(false);
  const [selectedTestPhases, setSelectedTestPhases] = useState<string[]>([]);
  const [uploadedFile, setUploadedFile] = useState<any>(null);
  // 添加Breaking Changes Modal状态
  const [isBreakingChangesModalVisible, setIsBreakingChangesModalVisible] = useState(false);
  // 添加预处理数据状态
  const [, setPreprocessData] = useState<PreprocessData[]>([]);

  const [pageBatchId, setPageBatchId] = useState<number | null>(null);

  // 添加环境列表状态
  const [loadingEnvironments, setLoadingEnvironments] = useState(false);
  const [selectedEnvironmentId, setSelectedEnvironmentId] = useState<string>('');
  // 添加爬取确认弹窗状态
  const [isCrawlConfirmModalVisible, setIsCrawlConfirmModalVisible] = useState(false);
  // 添加Recrawl模态框状态
  const [isRecrawlModalVisible, setIsRecrawlModalVisible] = useState(false);
  const [importFileId, setImportFileId] = useState<string | null>(null);
  const [importProjectId, setImportProjectId] = useState<string | null>(null);
  // 添加批量运行状态
  const [selectedBatchRunId, setSelectedBatchRunId] = useState<string>('');
  // 添加显示全部数据的状态
  const [showAllUploads, setShowAllUploads] = useState(false);
  const [showAllSuites, setShowAllSuites] = useState(false);
  const [showAllLibraries, setShowAllLibraries] = useState(false);
  // 添加选中的批次运行信息状态
  const [selectedBatchRunInfo, setSelectedBatchRunInfo] = useState<any>(null);
  // 添加编辑弹窗状态
  const [isEditModalVisible, setIsEditModalVisible] = useState(false);
  const [currentEditItem, setCurrentEditItem] = useState<PreprocessData | null>(null);
  const [editName, setEditName] = useState('');
  const [dashboardStats, setDashboardStats] = useState<any>(null);
  const [reportModalVisible, setReportModalVisible] = useState(false);

  const welcomeBannerRef = useRef<HTMLDivElement>(null);
  const assemblyLineRef = useRef<HTMLDivElement>(null);
  const importCardsRef = useRef<HTMLDivElement>(null);
  const [tourOpen, setTourOpen] = useState(false);

  useEffect(() => {
    // Project isolation: never request cross-project statistics. Without a
    // projectId the backend aggregates ALL projects — skip the fetch instead
    // of rendering mixed data.
    if (!projectId) return;
    getDashboardStatistics(Number(projectId))
      .then((res: any) => {
        if (res?.data?.Data) {
          setDashboardStats(res.data.Data);
        }
      })
      .catch(() => {
      });
  }, [projectId]);

  useEffect(() => {
    if (user === null) {
      try {
        const storedUser = localStorage.getItem(LOCALSTORAGE_USER_INFO);
        if (storedUser) {
          const parsedUser = JSON.parse(storedUser);
          setUser(parsedUser);
        }
      } catch (error) {
        console.error('Error parsing user info from localStorage:', error);
      }
    }
  }, []);

  useEffect(() => {
    const idFromParams = searchParams.get('projectId');
    const idFromStorage = localStorage.getItem('selectedProject') ?
      JSON.parse(localStorage.getItem('selectedProject')!) : null;
    setProjectId(idFromParams || idFromStorage);
  }, [searchParams]);

  // 在项目ID变化时获取环境列表
  useEffect(() => {
    if (projectId) {
      fetchEnvironmentList();
    }
  }, [projectId]);

  // 获取预处理数据
  const fetchPreprocessData = async () => {
    try {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return;
      const res = await GetBatchesByProjectId({ projectId: projectIdToUse });

      const data = res.data.Data;


      const formattedData = data.map((item: { Id: any; ProjectId: any; UserName: any; Status: null; StatusDescription: any; ProcessedCount: any; TotalCount: any; UploadTime: any; UploadTimeStr: any; IsApply: number; PreprocessingName: string; }) => ({
        id: item.Id,
        projectId: item.ProjectId,
        userName: item.UserName,
        status: item.Status, // 0 = In progress, 1 = Completed, null = Grabbing
        statusDescription: item.StatusDescription,
        processedCount: item.ProcessedCount,
        totalCount: item.TotalCount,
        uploadTime: item.UploadTime,
        uploadTimeStr: item.UploadTimeStr,
        isApply: item.IsApply, // 0 = 未应用到Library, 1 = 已应用到Library

        // 兼容性属性
        title: item.PreprocessingName || '',
        description: item.StatusDescription || '',
        progressText: 'Preprocessing Test Cases',
        currentCount: item.ProcessedCount,
        date: item.UploadTimeStr,
        showLastUpdate: true,
        showDropdown: item.Status === null, // 只有在 grabbing 状态显示下拉
        showRevoke: item.IsApply === 1, // 根据 IsApply 决定是否显示撤销按钮
      }));
      setPreprocessData(formattedData);
    } catch (error) {
      console.error('Error fetching preprocess data:', error);
    } finally {
    }
  };



  // 获取环境信息
  const {
    data: envData,
  } = useQuery({
    queryKey: ['environmentList', projectId],
    queryFn: async () => {
      if (!projectId) throw new Error('Project ID is required');
      const response = await GetListJsonEnvironment({ projectId });
      return response.data;
    },
    enabled: !!projectId,
  });

  const environments = envData?.Data || [];

  // 在组件加载和projectId变化时获取预处理数据
  useEffect(() => {
    fetchPreprocessData();
  }, [projectId]);

  // 获取库列表数据
  const { data: libraryData } = useQuery(
    ['libraryList', projectId],
    async () => {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return { data: { Data: [] } };
      const res = await getLibraryGet({
        pageSize: 20,
        pageIndex: 1,
        sort: "id",
        sortType: "desc",
        totalCount: 0,
        projectId: projectIdToUse,
        name: "",
        summeryinfo: true
      });
      return res.data;
    },
    {
      enabled: true,
      keepPreviousData: true,
    }
  );

  // 获取测试套件数据
  const { data: suiteData } = useQuery(
    ['suiteList', projectId],
    async () => {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return { data: { Data: [] } };
      return getSuiteList({
        pageSize: 5,
        pageIndex: 1,
        sort: "id",
        sortType: "desc",
        totalCount: 0,
        projectId: projectIdToUse,
        name: ""
      }).then(res => res.data);
    },
    {
      enabled: true,
      keepPreviousData: true,
    }
  );

  // 获取批量运行列表数据
  const { data: batchRunData } = useQuery(
    ['batchRunList', projectId],
    async () => {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return { data: { Data: [] } };
      return getBatchRunList({
        pageSize: 10,
        pageIndex: 1,
        sort: "id",
        sortType: "desc",
        totalCount: 0,
        projectId: projectIdToUse,
        name: ""
      }).then(res => res.data);
    },
    {
      enabled: true,
      keepPreviousData: true,
    }
  );

  // ─── Baseline Version card (spec: versioned-baseline-drift-triage Task 4.6) ───
  // DOM census batches (newest first) → current baseline version stamp +
  // last probe time. The newest batch may predate version stamping (empty
  // BaselineVersion), so the current version is the newest batch that HAS a
  // stamp; no stamped batch at all = baseline not seeded yet.
  const { data: censusBatchesData } = useQuery(
    ['domCensusBatchesLatest', projectId],
    async () => {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return { data: { Data: [] } };
      return getDomCensusBatches({ projectId: projectIdToUse, top: 10 });
    },
    {
      enabled: true,
      keepPreviousData: true,
    }
  );
  const censusBatches = censusBatchesData?.data?.Data ?? [];
  const latestCensusBatch = censusBatches.find(
    (batch: any) => String(batch?.BaselineVersion ?? '').trim() !== ''
  );
  const baselineVersion = String(latestCensusBatch?.BaselineVersion ?? '').trim();
  // Version master (master-data revision): formal version name resolved from
  // DriftVersionMasterEntity — displayed in place of the stable code when set.
  const baselineVersionName = String(latestCensusBatch?.VersionName ?? '').trim();
  const baselineProbeTime = latestCensusBatch?.ProbeTime
    ? dayjs(latestCensusBatch.ProbeTime).format('YYYY-MM-DD HH:mm')
    : '';

  // Per-version drift verdict counts for the Baseline Version card chips —
  // defaults to the latest baseline version. Skipped while not seeded.
  const { data: homeDriftSummary } = useQuery(
    ['driftVersionSummaryHome', projectId, baselineVersion],
    async () => {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return undefined;
      return getDriftVersionSummary({
        projectId: projectIdToUse,
        version: baselineVersion || undefined,
      });
    },
    {
      enabled: !!baselineVersion,
      keepPreviousData: true,
      refetchOnWindowFocus: false,
    }
  );
  const driftChangedCount = homeDriftSummary?.changed ?? 0;
  const driftDriftedCount = homeDriftSummary?.drifted ?? 0;
  const driftUnchangedCount = homeDriftSummary?.unchanged ?? 0;
  const driftNotCheckedCount = homeDriftSummary?.not_checked ?? 0;
  const driftVersionDistortion = homeDriftSummary?.version_distortion ?? false;
  // "Seeded" = the card resolved a real baseline versionCode (echoed by the
  // summary). Empty versionCode → show the "Not seeded / 未初始化" placeholder;
  // a versionCode with drifted/unchanged counts renders the version name + chips.
  const driftSummaryVersionCode = String(homeDriftSummary?.versionCode ?? '').trim();
  const driftSummaryVersionName = String(homeDriftSummary?.versionName ?? '').trim();
  const baselineSeeded = !!(baselineVersion || driftSummaryVersionCode);

  // Click a verdict chip → open the Library pre-filtered to that drift verdict +
  // baseline version (deep-link params consumed by Library.tsx: uiDriftStatus /
  // driftBaselineVersion). "Not Checked" is display-only (Library has no such
  // single-select filter).
  const navigateToDriftLibrary = (status: 'changed' | 'drifted' | 'unchanged') => {
    const params = new URLSearchParams({ uiDriftStatus: status });
    if (baselineVersion) params.set('driftBaselineVersion', baselineVersion);
    navigate(`/library?${params.toString()}`);
  };

  // ─── Role Handling tab (spec: role-permission-handling-and-case-dualization Task 5.2) ───
  // Per-status counts + wall_broken alarm + last handling time for the
  // Baseline Version card's second tab.
  const { data: homeRoleSummary } = useQuery(
    ['roleHandleSummaryHome', projectId],
    async () => {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return undefined;
      return getRoleHandleSummary(String(projectIdToUse));
    },
    {
      enabled: true,
      keepPreviousData: true,
      refetchOnWindowFocus: false,
    }
  );
  const roleWallCount = homeRoleSummary?.wall ?? 0;
  const rolePrivilegedCount = homeRoleSummary?.privileged ?? 0;
  const roleNeedsHumanCount = homeRoleSummary?.needs_human ?? 0;
  const roleWallBrokenCount = homeRoleSummary?.wall_broken ?? 0;
  // Medium-confidence privileged cases awaiting manual confirmation
  // (optional summary field; chip renders only when > 0).
  const rolePendingCount = homeRoleSummary?.pending ?? 0;
  const roleLastHandledAt = (() => {
    const raw = homeRoleSummary?.lastHandledAt || '';
    if (!raw) return '';
    const d = dayjs(raw);
    // Guard against C# DateTime.MinValue ("0001-01-01") / epoch sentinels.
    return d.isValid() && d.year() > 2000 ? d.format('YYYY-MM-DD HH:mm') : '';
  })();

  // Click a Role Handling chip → open the Library pre-filtered to that
  // RoleHandleStatus (deep-link param consumed by Library.tsx: roleHandleStatus).
  // The "待确认 / Pending" chip deep-links to the privileged status (pending
  // cases are privileged clones awaiting confirmation).
  const navigateToRoleLibrary = (status: 'role_wall' | 'role_privileged' | 'needs_human') => {
    const params = new URLSearchParams({ roleHandleStatus: status });
    navigate(`/library?${params.toString()}`);
  };

  // 监听选中的批次运行ID变化，更新批次运行信息
  useEffect(() => {
    if (selectedBatchRunId && batchRunData?.Data) {
      const selectedBatch = batchRunData.Data.find((item: any) => item.BatchRunId === selectedBatchRunId);
      setSelectedBatchRunInfo(selectedBatch);
    } else {
      setSelectedBatchRunInfo(null);
    }
  }, [selectedBatchRunId, batchRunData]);

  // 默认选中第一条 batch run，避免 View 点击无反应（selectedBatchRunId 为空）
  useEffect(() => {
    if (!selectedBatchRunId && Array.isArray(batchRunData?.Data) && batchRunData.Data.length > 0) {
      setSelectedBatchRunId(batchRunData.Data[0].BatchRunId);
    }
  }, [selectedBatchRunId, batchRunData]);

  const caseListData = libraryData?.Data?.slice(0, 5) || [];
  const testListData = suiteData?.Data?.slice(0, 5) || [];

  const uploadTestCase = () => {
    setIsCopyModalVisible(true);
  }

  // PRD上传配置
  const prdUploadProps = {
    name: 'file',
    maxCount: 1,
    showUploadList: false,
    beforeUpload: (file: any) => {
      setUploadedFile(file);
      setIsPrdModalVisible(true);
      return false;
    },
  };

  // 处理PRD上传确认
  const handlePrdUploadConfirm = async () => {
    if (!uploadedFile || selectedTestPhases.length === 0) {
      message.error('Please select a file and test phases');
      return;
    }

    // 从 localStorage 获取 projectId
    const projectString = localStorage.getItem('selectedProject');
    const selectedProject = projectString ? JSON.parse(projectString) : null;

    if (!selectedProject) {
      message.error('Selected project not found. Please select a project first');
      return;
    }

    setPrdUploading(true);
    const formData = new FormData();
    formData.append('file', uploadedFile);

    try {
      // 构造带 ProjectId 和 TestPhase 的 URL
      const urlParams = new URLSearchParams({
        TestPhase: selectedTestPhases.join(','),
        ProjectId: selectedProject, // 确保是字符串
      }).toString();

      const response = await fetch(
        `${import.meta.env.VITE_API_BASE_URL}/TestCase/UploadTestCaseByPRD?${urlParams}`,
        {
          method: 'POST',
          body: formData,
        }
      );

      const result = await response.json();

      if (result && result.Data && Array.isArray(result.Data)) {
        const fileUploadId = result.Data[0]?.FileUploadId ?? '0';

        if (fileUploadId !== undefined && fileUploadId !== null) {
          navigate('/prd', {
            state: {
              fileUploadId: fileUploadId,
              uploadData: result.Data,
              fileName: uploadedFile.name,
              testPhases: selectedTestPhases,
            },
          });
          message.success(`${uploadedFile.name} uploaded successfully`);
          setIsPrdModalVisible(false);
          setSelectedTestPhases([]);
          setUploadedFile(null);
        } else {
          message.error('Upload succeeded but no valid data returned');
        }
      } else {
        message.error('Invalid upload response format');
      }
    } catch (error) {
      console.error('PRD upload failed:', error);
      message.error('File upload failed');
    } finally {
      setPrdUploading(false);
    }
  };

  // 确认导入测试用例（Excel）
  const handleImportTestCase = async (values: any) => {
    const fileUploadId = values.id;
    const selectedProject = values.selectedProject;
    const preprocessingName = values.preprocessingName; // 获取预处理名称

    if (fileUploadId === null || fileUploadId === undefined || fileUploadId === '') {
      message.warning('No uploaded file ID received. Please upload again');
      return;
    }

    if (!selectedProject) {
      message.warning('Selected project info not found');
      return;
    }

    setImportType('excel');

    // 如果 preprocessingName 为 null，表示是直接导入 - 已经在 TableModal 中处理了
    // 这里只需要处理预处理导入
    if (preprocessingName !== null) {
      const res = await MakeSurePreProcessTestCase({
        ProjectId: selectedProject,
        FileUploadId: fileUploadId,
        TestAccountld: '',
        PreprocessingName: preprocessingName,
      });

      if (res.data.Tag === 1) {
        message.success(res.data.Message);
        setProcessModalVisible(true);
        setPageBatchId(res.data.Data);
      }
    }
    // 直接导入已经在 TableModal 中处理，这里不需要额外代码
  };
  // 处理Breaking Changes导入
  const handleImportBreakingChanges = async (params: {
    id: string | null;
    selectedProject: string | null;
    selectedChanges: any[]
  }) => {
    const { id, selectedProject, selectedChanges } = params;
    console.log('Breaking Changes import params:', { id, selectedProject, selectedChanges });

    if (!id) {
      message.warning('No uploaded file ID received. Please upload again');
      return;
    }
    if (!selectedProject) {
      message.warning('Selected project info not found');
      return;
    }

    try {
      // 这里可以调用相应的API来处理Breaking Changes导入
      // const importRes = await importBreakingChanges(selectedChanges);
      message.success('Breaking Changes imported successfully');
      setIsBreakingChangesModalVisible(false);
    } catch (error: any) {
      console.error('Breaking Changes import error:', error);
      message.error(`Import failed: ${error.message || 'Unknown error'}`);
    }
  };

  // 关闭导入确认模态框
  const closeImportConfirmModal = () => {
    setIsImportConfirmModalOpen(false);
    // setImportConfirmValues({
    //   optionType: 'select',
    //   libraryId: '',
    //   newLibraryName: '',
    //   description: ''
    // });
    // 清空选中的测试用例
    setSelectedTestCases([]);
    // 清空存储的ID
    setImportFileId(null);
    setImportProjectId(null);
  };

  // 处理导入确认表单提交
  const handleImportConfirm = async (values: any) => {
    // 使用存储的 importFileId 和 importProjectId，而不是从 values 中获取
    const currentFileId = importFileId;
    const currentProjectId = importProjectId;
    const currentTestCases = selectedTestCases;

    if (currentFileId === null || currentFileId === undefined || currentFileId === '') {
      message.warning('No uploaded file ID received. Please upload again');
      return;
    }

    if (!currentProjectId) {
      message.warning('Selected project info not found');
      return;
    }

    let libraryIdToUse = '';
    let testAccountId = '';
    try {
      // 如果用户选择创建新库
      if (values.optionType === 'create') {
        if (!values.newLibraryName?.trim()) {
          message.warning('Please enter a new library name');
          return;
        }
        const projectString = localStorage.getItem('selectedProject');
        const selectedProject = projectString ? JSON.parse(projectString) : null;
        // 创建新库
        const createRes = await libraryCreate({
          projectId: selectedProject,
          name: values.newLibraryName,
          description: values.description
        });
        if (createRes?.data?.Tag !== 1) {
          throw new Error(createRes?.data?.Message || 'Failed to create library');
        }
        libraryIdToUse = createRes.data.Data;
        message.success('Library created successfully');
      } else {
        // 使用现有库
        if (!values.libraryId) {
          message.warning('Please select a library');
          return;
        }
        libraryIdToUse = values.libraryId;
        // 根据libraryId查找对应的库项，获取AccountId
        const targetLibrary = caseListData.find((item: LibraryItem) => item.Id === libraryIdToUse);
        if (targetLibrary && targetLibrary.AccountId) {
          testAccountId = targetLibrary.AccountId;
        } else {
          console.warn('AccountId not found for the selected library, continuing');
        }
      }

      // 根据导入类型调用不同的API
      let importRes;
      if (importType === 'excel') {
        // Excel 文件导入
        importRes = await importBatchTestCase({
          ProjectId: currentProjectId,
          FileUploadId: currentFileId,
          TestAccountld: testAccountId,
          LibraryId: libraryIdToUse
        });

        if (importRes?.data?.Tag === 1) {
          message.success('Import succeeded');
          setTimeout(() => {
            navigate(`/library?libraryId=${libraryIdToUse}`);
          }, 1000);
        } else {
          throw new Error(importRes?.data?.Message || 'Import failed');
        }
      } else {
        // PRD 文件导入
        const updatedTestCases = currentTestCases.map(testCase => ({
          ...testCase,
          projectId: currentProjectId,
          libraryId: libraryIdToUse,
          fileUploadId: currentFileId.toString()
        }));
        importRes = await importPRD(updatedTestCases);

        if (importRes?.status !== 200) {
          throw new Error(importRes.data?.message || 'Import failed');
        }
        message.success('Import succeeded');
      }

      closeImportConfirmModal();
      setIsCopyModalVisible(false);

      // 清空存储的ID
      setImportFileId(null);
      setImportProjectId(null);

    } catch (error: any) {
      console.error('Import error details:', error);
      message.error(`Operation failed: ${error.message || 'Unknown error'}`);
    }
  };

  const handleProcessConfirm = () => {
    setProcessModalVisible(false);
    navigate('/preprocessing', {
      state: {
        batchId: pageBatchId,
        title: 'Preprocessing',
        status: 'In progress',
        buttonType: 'default'
      }
    });
  };

  // 添加获取本地存储项目信息的函数
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 获取环境列表数据 - 只在父组件获取一次
  const fetchEnvironmentList = async () => {
    if (loadingEnvironments) return;

    setLoadingEnvironments(true);
    try {
      const projectIdToUse = projectId || getSelectedProject();
      if (!projectIdToUse) return;
      const envResponse = await GetSiteAwareUpdateOutput({ projectId: projectIdToUse });


      if (envResponse?.data?.Data && Array.isArray(envResponse.data.Data)) {
        const transformedOptions = envResponse.data.Data.map((item: any) => {
          const lastModifiedDate = item.BaseModifyTime ? item.BaseModifyTime.split(' ')[0] : '';

          // 根据 SiteAwareRunStatus 设置 tagClass
          let tagClass: 'tagGrabbing' | 'tagPreprocessingInProgress' | 'tagPreprocessingCompleted' = 'tagGrabbing';
          switch (item.SiteAwareRunStatus) {
            case 0: // NoStart
              tagClass = 'tagGrabbing'; // 灰色
              break;
            case 1: // InProgress
              tagClass = 'tagPreprocessingInProgress'; // 蓝色
              break;
            case 2: // Completed
              tagClass = 'tagPreprocessingCompleted'; // 绿色
              break;
            default:
              tagClass = 'tagGrabbing';
          }

          return {
            key: item.EnvironmentId,
            environmentName: item.EnvironmentName,
            environmentId: item.EnvironmentId,
            ProjectId: item.ProjectId,
            date: lastModifiedDate,
            envType: item.Description || `${item.EnvironmentName} Environment`,
            url: item.HomePageURL,
            tagClass: tagClass, // 添加 tagClass
            selected: false,
            siteAwareRunStatus: item.SiteAwareRunStatus, // 0, 1, 2
            lastUpdateTime: item.LastUpdateTime ? dayjs(item.LastUpdateTime).format('YYYY-MM-DD') : '', // 最后更新时间
          };
        });

        // 检查是否有保存的选择
        const savedEnvId = sessionStorage.getItem('selectedEnvironmentId');
        let defaultSelectedIndex = 0;

        if (savedEnvId) {
          const savedIndex = transformedOptions.findIndex((opt: { key: string; }) => opt.key === savedEnvId);
          if (savedIndex !== -1) {
            defaultSelectedIndex = savedIndex;
          }
        }

        // 设置选中状态
        // 设置当前选中项
        if (transformedOptions.length > 0) {
          const selectedOption = transformedOptions[defaultSelectedIndex];
          setSelectedEnvironmentId(selectedOption.environmentId);
        }
      } else {
        message.warning('No environment data available');
      }
    } catch (error) {
      console.error('Failed to load environment list:', error);
      message.error('Failed to load environment list.');
    } finally {
      setLoadingEnvironments(false);
    }
  };

  // 处理开始抓取操作
  const handleConfirmCrawling = async () => {
    try {
      // 调用接口，传入 projectId, environmentId, 和 level (根据你的接口定义，level通常为0)
      const res = await SiteAwareRun({
        projectId: projectId,
        environmentId: selectedEnvironmentId,
        level: 0 // 根据后端要求，默认为0
      });

      // 处理响应
      if (res.data?.Tag === 1) { // 假设 Tag 1 代表成功，根据实际返回结构调整
        message.success(res.data.Message || 'Crawling started successfully');
        // 可以选择刷新环境列表以更新状态
        fetchEnvironmentList();
      } else {
        message.error(res.data?.Message || 'Failed to start crawling');
      }
    } catch (error: any) {
      message.error(`Request failed: ${error.message}`);
    } finally {
      setIsCrawlConfirmModalVisible(false);
    }
  };

  // 关闭编辑弹窗
  const handleCloseEditModal = () => {
    setIsEditModalVisible(false);
    setCurrentEditItem(null);
    setEditName('');
  };

  // 提交编辑
  const handleSubmitEdit = async () => {
    if (!currentEditItem) return;

    try {
      const urlParams = new URLSearchParams({
        batchId: currentEditItem.id.toString(),
        preprocessingName: editName
      }).toString();

      const response = await fetch(`${import.meta.env.VITE_API_BASE_URL}/CaseArchive/UpdateBatchPreprocessingName?${urlParams}`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json'
        }
      });

      const result = await response.json();

      if (result?.Tag === 1) {
        message.success('Update successful');
        // 刷新预处理数据
        fetchPreprocessData();
        handleCloseEditModal();
      } else {
        message.error(result?.Message || 'Update failed');
      }
    } catch (error: any) {
      console.error('Edit error:', error);
      message.error(`Update failed: ${error.message}`);
    }
  };

  // 动态生成导入确认字段配置
  const getImportConfirmFields = (): FieldConfig[] => {
    const libraryOptions = (libraryData?.Data || []).map((lib: LibraryItem) => ({
      label: lib.Name,
      value: lib.Id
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

  return (
    <div className={styles.home}>

      {/* ──────────────────────────────────────────────────────────
       * HERO BANNER — Grand gradient with 4 KPI tiles
       * Real data from dashboardStats API
       * ────────────────────────────────────────────────────────── */}
      <section className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroTop}>
            <div className={styles.heroTitleBlock}>
              <span className={styles.heroEyebrow}>
                <i className="fas fa-bolt" /> AI Testing Coworker
              </span>
              <h1 className={styles.heroTitle}>
                Welcome back, {user?.UserName || 'User'}.
              </h1>
              <p className={styles.heroSubtitle}>
                One platform for AI Native test generation, execution, and sedimentation.
                Upload cases, run suites, audit coverage, and sign-off PO decisions — all in one place.
              </p>
            </div>
            <div className={styles.heroBadgeRow}>
              <span className={styles.heroBadge}>
                <i className="far fa-clock" /> {dayjs().format('MMM D, YYYY')}
              </span>
              <span className={`${styles.heroBadge} ${styles.heroBadgeGreen}`}>
                <i className="fas fa-circle" style={{ fontSize: 8 }} /> All systems operational
              </span>
              {environments.length > 0 ? (
                <span className={styles.heroBadge}>
                  <i className="fas fa-server" /> {environments.length} environment{environments.length > 1 ? 's' : ''}
                </span>
              ) : null}
            </div>
          </div>

          {/* Harness Console is now embedded as the first tab in HarnessShowcase
              (below). No separate button needed. */}

          {/* 4 KPI tiles — real data */}
          <div className={styles.kpiGrid}>
            <div className={styles.kpiTile}>
              <div className={styles.kpiLabel}>Total Test Cases</div>
              <div className={styles.kpiValue}>
                {(dashboardStats?.TotalTestCases ?? 0).toLocaleString()}
              </div>
              <div className={styles.kpiDelta}>Across all libraries</div>
            </div>
            <div className={styles.kpiTile}>
              <div className={styles.kpiLabel}>Asset Libraries</div>
              <div className={styles.kpiValue}>
                {(dashboardStats?.TotalLibraries ?? 0).toLocaleString()}
              </div>
              <div className={styles.kpiDelta}>Reusable case archives</div>
            </div>
            <div className={styles.kpiTile}>
              <div className={styles.kpiLabel}>Active Suites</div>
              <div className={styles.kpiValue}>
                {(dashboardStats?.ActiveSuites ?? 0).toLocaleString()}
              </div>
              <div className={styles.kpiDelta}>In execution rotation</div>
            </div>
            <div className={styles.kpiTile}>
              <div className={styles.kpiLabel}>Batch Runs</div>
              <div className={styles.kpiValue}>
                {(batchRunData?.Data?.length ?? 0).toLocaleString()}
              </div>
              <div className={styles.kpiDelta}>{batchRunData?.Data?.length ? 'Recently executed' : 'No runs yet'}</div>
            </div>
          </div>
        </div>
      </section>

      <div className={styles.sectionWrap}>

        {/* ──────────────────────────────────────────────────────────
         * PIPELINE — 5-stage assembly line with real counts
         * Upload → Library → Suite → Batch Run → Results
         * ────────────────────────────────────────────────────────── */}
        <div className={styles.sectionHead}>
          <div className={styles.sectionHeadLeft}>
            <div className={styles.sectionHeadIcon}>
              <i className="fas fa-stream" />
            </div>
            <div>
              <h2 className={styles.sectionHeadTitle}>Testing Pipeline</h2>
              <div className={styles.sectionHeadSubtitle}>
                End-to-end flow from upload to execution. Click any stage to jump.
              </div>
            </div>
          </div>
        </div>

        <div className={styles.pipeline}>
          <div className={styles.pipelineTrack}>
            <div
              className={styles.pipelineNode}
              onClick={() => uploadTestCase()}
            >
              <div className={styles.pipelineNodeIcon}><i className="fas fa-cloud-upload-alt" /></div>
              <div className={styles.pipelineNodeLabel}>Upload</div>
              <div className={styles.pipelineNodeCount}>
                {(dashboardStats?.TotalTestCases ?? 0).toLocaleString()}
              </div>
              <div className={styles.pipelineNodeMeta}>test cases</div>
            </div>
            <div className={styles.pipelineArrow}><i className="fas fa-chevron-right" /></div>
            <div
              className={styles.pipelineNode}
              onClick={() => document.getElementById('library-activity')?.scrollIntoView({ behavior: 'smooth' })}
            >
              <div className={styles.pipelineNodeIcon}><i className="fas fa-layer-group" /></div>
              <div className={styles.pipelineNodeLabel}>Library</div>
              <div className={styles.pipelineNodeCount}>
                {(dashboardStats?.TotalLibraries ?? libraryData?.Data?.length ?? 0).toLocaleString()}
              </div>
              <div className={styles.pipelineNodeMeta}>asset libraries</div>
            </div>
            <div className={styles.pipelineArrow}><i className="fas fa-chevron-right" /></div>
            <div
              className={styles.pipelineNode}
              onClick={() => document.getElementById('suites-activity')?.scrollIntoView({ behavior: 'smooth' })}
            >
              <div className={styles.pipelineNodeIcon}><i className="fas fa-sitemap" /></div>
              <div className={styles.pipelineNodeLabel}>Suites</div>
              <div className={styles.pipelineNodeCount}>
                {(dashboardStats?.ActiveSuites ?? suiteData?.Data?.length ?? 0).toLocaleString()}
              </div>
              <div className={styles.pipelineNodeMeta}>active suites</div>
            </div>
            <div className={styles.pipelineArrow}><i className="fas fa-chevron-right" /></div>
            <div
              className={styles.pipelineNode}
              onClick={() => document.getElementById('batchrun-activity')?.scrollIntoView({ behavior: 'smooth' })}
            >
              <div className={styles.pipelineNodeIcon}><i className="fas fa-play-circle" /></div>
              <div className={styles.pipelineNodeLabel}>Batch Run</div>
              <div className={styles.pipelineNodeCount}>
                {(batchRunData?.Data?.length ?? 0).toLocaleString()}
              </div>
              <div className={styles.pipelineNodeMeta}>batch runs</div>
            </div>
            <div className={styles.pipelineArrow}><i className="fas fa-chevron-right" /></div>
            <div
              className={styles.pipelineNode}
              onClick={() => navigate('/runpass')}
            >
              <div className={styles.pipelineNodeIcon}><i className="fas fa-flag-checkered" /></div>
              <div className={styles.pipelineNodeLabel}>Results</div>
              <div className={styles.pipelineNodeCount}>
                {selectedBatchRunInfo?.SuccessCaseCount ?? 0}
              </div>
              <div className={styles.pipelineNodeMeta}>last pass count</div>
            </div>
          </div>
        </div>

        {/* ──────────────────────────────────────────────────────────
         * CAPABILITY MATRIX — 8 feature cards
         * Each card: icon + title + description + real stat + CTA
         * ────────────────────────────────────────────────────────── */}
        <div className={styles.sectionHead}>
          <div className={styles.sectionHeadLeft}>
            <div className={`${styles.sectionHeadIcon} ${styles.sectionHeadIconPink}`}>
              <i className="fas fa-th-large" />
            </div>
            <div>
              <h2 className={styles.sectionHeadTitle}>Platform Capabilities</h2>
              <div className={styles.sectionHeadSubtitle}>
                Eight core features covering the entire AI testing lifecycle.
              </div>
            </div>
          </div>
        </div>

        <div className={styles.capabilityGrid}>
          {/* 1. CQ Quality Assurance — scrolls to embedded Harness Console tab */}
          <div
            className={`${styles.capabilityCard} ${styles.accentPurple}`}
            onClick={() => {
              const el = document.getElementById('harness-showcase');
              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} purple`}>
                <i className="fas fa-shield-alt" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  <i className="fas fa-check-circle" />
                </div>
                <div className={styles.capabilityStatLabel}>Assured</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>CQ Quality Assurance</h3>
            <p className={styles.capabilityDesc}>
              Competency-question coverage, executable rate, pass rate, and answer rate KPIs across the harness pipeline.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>View KPIs <i className="fas fa-arrow-right" /></span>
              <span className={`${styles.capabilityTag} ${styles.capabilityTagGreen}`}>CQ</span>
            </div>
          </div>

          {/* 2. Upload Test Cases */}
          <div
            className={styles.capabilityCard}
            onClick={() => uploadTestCase()}
          >
            <div className={styles.capabilityIconRow}>
              <div className={styles.capabilityIcon}>
                <i className="fas fa-file-upload" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  {(dashboardStats?.TotalTestCases ?? 0).toLocaleString()}
                </div>
                <div className={styles.capabilityStatLabel}>Cases</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Upload Test Cases</h3>
            <p className={styles.capabilityDesc}>
              Excel, Word, CSV — max 500MB. Preprocess and apply to asset library.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>Select files <i className="fas fa-arrow-right" /></span>
              <span className={styles.capabilityTag}>EXCEL</span>
            </div>
          </div>

          {/* 3. Upload PRD */}
          <div
            className={`${styles.capabilityCard} ${styles.accentGreen}`}
            onClick={() => setIsPrdModalVisible(true)}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} green`}>
                <i className="fas fa-file-alt" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>AI</div>
                <div className={styles.capabilityStatLabel}>Generated</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Upload PRD</h3>
            <p className={styles.capabilityDesc}>
              Generate test cases from requirements documents via AI. Choose test phases.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>Select PRD <i className="fas fa-arrow-right" /></span>
              <span className={`${styles.capabilityTag} ${styles.capabilityTagGreen}`}>AI</span>
            </div>
          </div>

          {/* 4. Breaking Changes */}
          <div
            className={`${styles.capabilityCard} ${styles.accentOrange}`}
            onClick={() => setIsBreakingChangesModalVisible(true)}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} orange`}>
                <i className="fas fa-code-branch" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  <i className="fas fa-bolt" />
                </div>
                <div className={styles.capabilityStatLabel}>Instant</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Breaking Changes</h3>
            <p className={styles.capabilityDesc}>
              Upload change list for instant impact analysis across all test suites.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>Analyze <i className="fas fa-arrow-right" /></span>
              <span className={`${styles.capabilityTag} ${styles.capabilityTagOrange}`}>AUDIT</span>
            </div>
          </div>

          {/* 5. Test Suite Management */}
          <div
            className={styles.capabilityCard}
            onClick={() => navigate('/suite')}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} cyan`}>
                <i className="fas fa-sitemap" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  {(dashboardStats?.ActiveSuites ?? suiteData?.Data?.length ?? 0).toLocaleString()}
                </div>
                <div className={styles.capabilityStatLabel}>Suites</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Test Suite Management</h3>
            <p className={styles.capabilityDesc}>
              Organize cases into suites. Track pass/fail rates and execution history.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>View Suites <i className="fas fa-arrow-right" /></span>
              <span className={styles.capabilityTag}>SUITE</span>
            </div>
          </div>

          {/* 6. Asset Library */}
          <div
            className={styles.capabilityCard}
            onClick={() => navigate('/library')}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} gray`}>
                <i className="fas fa-database" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  {(dashboardStats?.TotalLibraries ?? libraryData?.Data?.length ?? 0).toLocaleString()}
                </div>
                <div className={styles.capabilityStatLabel}>Libraries</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Asset Library</h3>
            <p className={styles.capabilityDesc}>
              Reusable case archives shared across projects. Versioned and tagged.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>Open Library <i className="fas fa-arrow-right" /></span>
              <span className={styles.capabilityTag}>LIBRARY</span>
            </div>
          </div>

          {/* 7. Batch Run Execution */}
          <div
            className={`${styles.capabilityCard} ${styles.accentPink}`}
            onClick={() => navigate('/runpass')}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} pink`}>
                <i className="fas fa-play-circle" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  {(batchRunData?.Data?.length ?? 0).toLocaleString()}
                </div>
                <div className={styles.capabilityStatLabel}>Runs</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Batch Run Execution</h3>
            <p className={styles.capabilityDesc}>
              Silent or Monitor mode. Real-time progress with auto-heal on failure.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>New Run <i className="fas fa-arrow-right" /></span>
              <span className={`${styles.capabilityTag} ${styles.capabilityTagPink}`}>RUN</span>
            </div>
          </div>

          {/* 8. Environment Management */}
          <div
            className={styles.capabilityCard}
            onClick={() => navigate('/site')}
          >
            <div className={styles.capabilityIconRow}>
              <div className={`${styles.capabilityIcon} green`}>
                <i className="fas fa-server" />
              </div>
              <div className={styles.capabilityStat}>
                <div className={styles.capabilityStatValue}>
                  {environments.length}
                </div>
                <div className={styles.capabilityStatLabel}>Envs</div>
              </div>
            </div>
            <h3 className={styles.capabilityTitle}>Environment Management</h3>
            <p className={styles.capabilityDesc}>
              Configure target environments. Trigger site-aware crawling and updates.
            </p>
            <div className={styles.capabilityFooter}>
              <span className={styles.capabilityCta}>View Envs <i className="fas fa-arrow-right" /></span>
              <span className={styles.capabilityTag}>ENV</span>
            </div>
          </div>
        </div>

        {/* ──────────────────────────────────────────────────────────
         * RECENT ACTIVITY — 3 cards with real data
         * Recent Suites / Asset Library / Batch Run History
         * ────────────────────────────────────────────────────────── */}
        <div className={styles.sectionHead}>
          <div className={styles.sectionHeadLeft}>
            <div className={`${styles.sectionHeadIcon} ${styles.sectionHeadIconGreen}`}>
              <i className="fas fa-history" />
            </div>
            <div>
              <h2 className={styles.sectionHeadTitle}>Recent Activity</h2>
              <div className={styles.sectionHeadSubtitle}>
                Live snapshots from your project data.
              </div>
            </div>
          </div>
        </div>

        <div className={styles.activityGrid}>
          {/* Recent Test Suites — blue accent */}
          <div id="suites-activity" className={`${styles.activityCard} ${styles.activityCardBlue}`}>
            <div className={styles.activityCardHead}>
              <h3 className={styles.activityCardTitle}>
                <span className={`${styles.activityCardTitleIcon} ${styles.iconBlue}`}>
                  <i className="fas fa-sitemap" />
                </span>
                Recent Test Suites
              </h3>
              <a
                href="#"
                className={styles['text-small']}
                onClick={(e) => { e.preventDefault(); setShowAllSuites(!showAllSuites); }}
              >
                {showAllSuites ? 'Show less' : 'View all'}
              </a>
            </div>
            {/* Stat summary row */}
            <div className={styles.activityStatRow}>
              <div className={styles.activityStatItem}>
                <div className={styles.activityStatValue}>{testListData.length}</div>
                <div className={styles.activityStatLabel}>Suites</div>
              </div>
              <div className={styles.activityStatItem}>
                <div className={styles.activityStatValue}>
                  {testListData.reduce((s: number, d: SuiteItem) => s + (d.Count || 0), 0).toLocaleString()}
                </div>
                <div className={styles.activityStatLabel}>Cases</div>
              </div>
              <div className={styles.activityStatItem}>
                <div className={`${styles.activityStatValue} ${styles.statGreen}`}>
                  {testListData.reduce((s: number, d: SuiteItem) => s + (d.Pass || 0), 0)}
                </div>
                <div className={styles.activityStatLabel}>Passed</div>
              </div>
            </div>
            <ul className={styles.activityList}>
              {testListData.length > 0 ? (
                (showAllSuites ? testListData : testListData.slice(0, 5)).map((data: SuiteItem, index: number) => (
                  <li
                    key={index}
                    className={styles.activityItem}
                    onClick={() => navigate(`/suite?suiteId=${data.Id}`)}
                  >
                    <div className={styles.activityItemLeft}>
                      <div className={`${styles.activityItemIcon} ${styles.iconBlue}`}>
                        <i className="fas fa-layer-group" />
                      </div>
                      <div className={styles.activityItemInfo}>
                        <div className={styles.activityItemTitle}>{data.Name}</div>
                        <div className={styles.activityItemMeta}>
                          {String(data.Count || 0)} cases · {dayjs(data.BaseModifyTime).format('MMM D')}
                        </div>
                      </div>
                    </div>
                    <div className={styles.activityItemRight}>
                      <span
                        className={styles.activityItemBadge}
                        style={{
                          background: '#eef4ff',
                          color: '#00359B',
                        }}
                      >
                        {data.Pass || 0}✓ {data.Fail || 0}❌
                      </span>
                    </div>
                  </li>
                ))
              ) : (
                <li className={styles.activityEmpty}>
                  <i className="fas fa-inbox" style={{ fontSize: 24, color: '#9ca3af', marginBottom: 8, display: 'block' }} />
                  No suites yet. Upload test cases to get started.
                </li>
              )}
            </ul>
          </div>

          {/* Asset Library — green accent */}
          <div id="library-activity" className={`${styles.activityCard} ${styles.activityCardGreen}`}>
            <div className={styles.activityCardHead}>
              <h3 className={styles.activityCardTitle}>
                <span className={`${styles.activityCardTitleIcon} ${styles.iconGreen}`}>
                  <i className="fas fa-database" />
                </span>
                Asset Library
              </h3>
              <a
                href="#"
                className={styles['text-small']}
                onClick={(e) => { e.preventDefault(); setShowAllLibraries(!showAllLibraries); }}
              >
                {showAllLibraries ? 'Show less' : 'View all'}
              </a>
            </div>
            {/* Stat summary row */}
            <div className={styles.activityStatRow}>
              <div className={styles.activityStatItem}>
                <div className={styles.activityStatValue}>{caseListData.length}</div>
                <div className={styles.activityStatLabel}>Libraries</div>
              </div>
              <div className={styles.activityStatItem}>
                <div className={styles.activityStatValue}>
                  {caseListData.reduce((s: number, d: LibraryItem) => s + Number(d.Count || 0), 0).toLocaleString()}
                </div>
                <div className={styles.activityStatLabel}>Cases</div>
              </div>
              <div className={styles.activityStatItem}>
                <div className={`${styles.activityStatValue} ${styles.statGreen}`}>
                  {caseListData.length > 0 ? '100%' : '—'}
                </div>
                <div className={styles.activityStatLabel}>Ready</div>
              </div>
            </div>
            <ul className={styles.activityList}>
              {caseListData.length > 0 ? (
                (showAllLibraries ? caseListData : caseListData.slice(0, 5)).map((data: LibraryItem, index: number) => (
                  <li
                    key={index}
                    className={styles.activityItem}
                    onClick={() => navigate(`/library?libraryId=${data.Id}`)}
                  >
                    <div className={styles.activityItemLeft}>
                      <div className={`${styles.activityItemIcon} ${styles.iconGreen}`}>
                        <i className="fas fa-book" />
                      </div>
                      <div className={styles.activityItemInfo}>
                        <div className={styles.activityItemTitle}>{data.Name}</div>
                        <div className={styles.activityItemMeta}>
                          {String(data.Count)} cases
                        </div>
                      </div>
                    </div>
                    <div className={styles.activityItemRight}>
                      <span
                        className={styles.activityItemBadge}
                        style={{
                          background: '#ecfdf5',
                          color: '#059669',
                        }}
                      >
                        <i className="fas fa-check-circle" /> Ready
                      </span>
                    </div>
                  </li>
                ))
              ) : (
                <li className={styles.activityEmpty}>
                  <i className="fas fa-inbox" style={{ fontSize: 24, color: '#9ca3af', marginBottom: 8, display: 'block' }} />
                  No libraries yet. Upload test cases to create one.
                </li>
              )}
            </ul>
          </div>

          {/* Batch Run History — pink accent */}
          <div id="batchrun-activity" className={`${styles.activityCard} ${styles.activityCardPink}`}>
            <div className={styles.activityCardHead}>
              <h3 className={styles.activityCardTitle}>
                <span className={`${styles.activityCardTitleIcon} ${styles.iconPink}`}>
                  <i className="fas fa-rocket" />
                </span>
                Batch Run History
              </h3>
              <a
                href="#"
                className={styles['text-small']}
                onClick={(e) => { e.preventDefault(); setShowAllUploads(!showAllUploads); }}
              >
                {showAllUploads ? 'Show less' : 'View all'}
              </a>
            </div>
            {/* Stat summary row */}
            <div className={styles.activityStatRow}>
              <div className={styles.activityStatItem}>
                <div className={styles.activityStatValue}>{batchRunData?.Data?.length ?? 0}</div>
                <div className={styles.activityStatLabel}>Runs</div>
              </div>
              <div className={styles.activityStatItem}>
                <div className={`${styles.activityStatValue} ${styles.statGreen}`}>
                  {(batchRunData?.Data ?? []).reduce((s: number, d: any) => s + (d.SuccessCaseCount || 0), 0)}
                </div>
                <div className={styles.activityStatLabel}>Passed</div>
              </div>
              <div className={styles.activityStatItem}>
                <div className={`${styles.activityStatValue} ${styles.statOrange}`}>
                  {(batchRunData?.Data ?? []).reduce((s: number, d: any) => s + (d.FailedCaseCount || 0), 0)}
                </div>
                <div className={styles.activityStatLabel}>Failed</div>
              </div>
            </div>
            <ul className={styles.activityList}>
              {batchRunData?.Data?.length ? (
                (showAllUploads ? batchRunData.Data : batchRunData.Data.slice(0, 5)).map((item: any, index: number) => (
                  <li
                    key={index}
                    className={styles.activityItem}
                    onClick={() => {
                      setSelectedBatchRunId(item.BatchRunId);
                      navigate('/runpass', {
                        state: {
                          batchRunId: item.BatchRunId,
                          isExistingRun: true,
                          targetStep: 3,
                          fromHomeView: true,
                        },
                      });
                    }}
                  >
                    <div className={styles.activityItemLeft}>
                      <div className={`${styles.activityItemIcon} ${styles.iconPink}`}>
                        <i className="fas fa-play-circle" />
                      </div>
                      <div className={styles.activityItemInfo}>
                        <div className={styles.activityItemTitle}>{item.TestingPhase || `Batch ${item.BatchRunId}`}</div>
                        <div className={styles.activityItemMeta}>
                          {dayjs(item.CreateTime).format('MMM D, HH:mm')}
                        </div>
                      </div>
                    </div>
                    <div className={styles.activityItemRight}>
                      <span
                        className={styles.activityItemBadge}
                        style={{
                          background: (item.FailedCaseCount || 0) === 0 ? '#ecfdf5' : '#fffbeb',
                          color: (item.FailedCaseCount || 0) === 0 ? '#059669' : '#d97706',
                        }}
                      >
                        {item.SuccessCaseCount || 0}✓ {item.FailedCaseCount || 0}❌
                      </span>
                    </div>
                  </li>
                ))
              ) : (
                <li className={styles.activityEmpty}>
                  <i className="fas fa-inbox" style={{ fontSize: 24, color: '#9ca3af', marginBottom: 8, display: 'block' }} />
                  No batch runs yet. Start one from the Run Pass page.
                </li>
              )}
            </ul>
          </div>
        </div>

        {/* ──────────────────────────────────────────────────────────
         * BASELINE VERSION — versioned UI-drift triage overview
         * (spec: versioned-baseline-drift-triage Task 4.6).
         * Main line: latest DOM census batch BaselineVersion + ProbeTime.
         * Chips navigate to the Library pre-filtered by drift verdict.
         * ────────────────────────────────────────────────────────── */}
        <div id="baseline-version-card" className={styles.activityCard} style={{ marginBottom: 32 }}>
          <div className={styles.activityCardHead}>
            <h3 className={styles.activityCardTitle}>
              <span className={`${styles.activityCardTitleIcon} ${styles.iconBlue}`}>
                <i className="fas fa-code-branch" />
              </span>
              Baseline Version
            </h3>
            <span className={styles.activityItemMeta}>
              Last probe: {baselineProbeTime || '—'}
            </span>
          </div>
          {/* Dual tab (spec: role-permission-handling-and-case-dualization Task 5.2):
              tab1 = Version (existing drift-triage overview, unchanged),
              tab2 = Role Handling (wall/privileged/needs_human chips + wall_broken
              alarm + last handled time). Chips deep-link into the Library. */}
          <Tabs
            defaultActiveKey="version"
            items={[
              {
                key: 'version',
                label: 'Version',
                children: (
                  <>
                    {/* Main row: current baseline version (big) — placeholder only
                        when no versionCode could be resolved (not seeded) */}
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', padding: '14px 0 10px' }}>
                      <span className={styles.activityStatValue} style={{ fontSize: 28 }}>
                        {driftSummaryVersionName
                          || baselineVersionName
                          || driftSummaryVersionCode
                          || baselineVersion
                          || (baselineSeeded ? '' : 'Not seeded')}
                      </span>
                    </div>
                    {/* Count chips — Changed/Unchanged/Legacy Drift deep-link into the Library with drift filters */}
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', paddingBottom: 14 }}>
                      <span
                        className={styles.chip}
                        style={{ background: '#fffbeb', borderColor: '#fde68a', color: '#b45309' }}
                        onClick={() => navigateToDriftLibrary('changed')}
                      >
                        <i className="fas fa-exclamation-circle" style={{ color: '#d97706' }} />
                        Changed ({driftChangedCount})
                        <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                      </span>
                      <span
                        className={styles.chip}
                        style={{ background: '#ecfdf5', borderColor: '#a7f3d0', color: '#047857' }}
                        onClick={() => navigateToDriftLibrary('unchanged')}
                      >
                        <i className="fas fa-check-circle" style={{ color: '#059669' }} />
                        Unchanged ({driftUnchangedCount})
                        <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                      </span>
                      <span
                        className={styles.chip}
                        style={{ background: '#f5f3ff', borderColor: '#ddd6fe', color: '#6d28d9' }}
                        onClick={() => navigateToDriftLibrary('drifted')}
                      >
                        <i className="fas fa-history" style={{ color: '#7c3aed' }} />
                        Legacy Drift ({driftDriftedCount})
                        <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                      </span>
                      <span
                        className={styles.chip}
                        style={{ background: '#f3f4f6', borderColor: '#e5e7eb', color: '#6b7280', cursor: 'default' }}
                      >
                        <i className="fas fa-hourglass-half" style={{ color: '#9ca3af' }} />
                        Not Checked ({driftNotCheckedCount})
                      </span>
                    </div>
                    {/* Reconciliation caption: the four buckets are exhaustive and sum
                        to the project's non-deleted case count — answers inline the
                        "why Legacy Drift 72 but Changed 0" question (the drifted rows
                        are pre-versioning verdicts, not part of the 0.1.0 diff). */}
                    <div style={{ fontSize: 12, color: '#6b7280', paddingBottom: 12, lineHeight: 1.6 }}>
                      {driftChangedCount + driftUnchangedCount + driftDriftedCount + driftNotCheckedCount} cases total ·
                      Changed / Unchanged = versioned diff vs this baseline ·
                      Legacy Drift = pre-versioning verdicts awaiting re-check ·
                      Not Checked = no drift verdict yet
                    </div>
                    {/* Version-distortion guard: element-set differences found while the FE package version was NOT bumped */}
                    {driftVersionDistortion ? (
                      <div style={{ fontSize: 12, color: '#d97706', display: 'flex', alignItems: 'center', gap: 6, paddingBottom: 4 }}>
                        <i className="fas fa-exclamation-triangle" />
                        Code changed but version not updated
                      </div>
                    ) : null}
                  </>
                ),
              },
              {
                key: 'roleHandling',
                label: 'Role Handling',
                children: (
                  <>
                    {/* Count chips — wall/privileged/needs_human deep-link into the Library
                        with the roleHandleStatus filter (same chip pattern as tab1) */}
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', padding: '14px 0 10px' }}>
                      <span
                        className={styles.chip}
                        style={{ background: '#fffbeb', borderColor: '#fde68a', color: '#b45309' }}
                        onClick={() => navigateToRoleLibrary('role_wall')}
                      >
                        <i className="fas fa-shield-alt" style={{ color: '#d97706' }} />
                        Wall ({roleWallCount})
                        <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                      </span>
                      <span
                        className={styles.chip}
                        style={{ background: '#eff6ff', borderColor: '#bfdbfe', color: '#1d4ed8' }}
                        onClick={() => navigateToRoleLibrary('role_privileged')}
                      >
                        <i className="fas fa-user-shield" style={{ color: '#2563eb' }} />
                        Privileged ({rolePrivilegedCount})
                        <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                      </span>
                      <span
                        className={styles.chip}
                        style={{ background: '#f3f4f6', borderColor: '#e5e7eb', color: '#6b7280' }}
                        onClick={() => navigateToRoleLibrary('needs_human')}
                      >
                        <i className="fas fa-user-edit" style={{ color: '#9ca3af' }} />
                        Needs Human ({roleNeedsHumanCount})
                        <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                      </span>
                      {rolePendingCount > 0 && (
                        <span
                          className={styles.chip}
                          style={{ background: '#fff7e6', borderColor: '#ffd591', color: '#d46b08' }}
                          onClick={() => navigateToRoleLibrary('role_privileged')}
                        >
                          <i className="fas fa-hourglass-half" style={{ color: '#fa8c16' }} />
                          Pending ({rolePendingCount})
                          <i className="fas fa-arrow-right" style={{ color: '#c5c9d1' }} />
                        </span>
                      )}
                    </div>
                    {/* SECURITY alarm: wall cases whose re-run produced a business-success
                        signal — the permission wall no longer blocks. Red highlight chip. */}
                    {roleWallBrokenCount > 0 && (
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', paddingBottom: 8 }}>
                        <span
                          className={styles.chip}
                          style={{ background: '#fef2f2', borderColor: '#dc2626', color: '#b91c1c', fontWeight: 700 }}
                        >
                          <i className="fas fa-exclamation-triangle" style={{ color: '#dc2626' }} />
                          Wall Broken ({roleWallBrokenCount})
                        </span>
                      </div>
                    )}
                    <div style={{ fontSize: 12, color: '#6b7280', paddingBottom: 4 }}>
                      Last handled: {roleLastHandledAt || '—'}
                    </div>
                  </>
                ),
              },
            ]}
          />
        </div>

        {/* ─── HARNESS SHOWCASE ─── 5-Tab Architecture: Pipeline / Execution / Coordination / AI Augmentation / LLM Usage ─── */}
        <HarnessShowcase
          projectId={projectId}
          onOpenReportModal={() => setReportModalVisible(true)}
        />

      </div>

      {/* Hidden refs for Tour compatibility (legacy welcome banner / assembly line / import cards) */}
      <div ref={welcomeBannerRef} style={{ display: 'none' }} />
      <div ref={assemblyLineRef} style={{ display: 'none' }} />
      <div ref={importCardsRef} style={{ display: 'none' }} />



      {/* 页脚 */}
      <div className={styles['footer']}>
        <span>© Centific 2026 · Terms · Privacy · SOC2/GDPR compliant</span>
        <span><i className="fas fa-circle" style={{ color: '#00c853', fontSize: '8px', marginRight: '4px' }} /> All systems operational</span>
      </div>

      {/* Pipeline Run Report Modal — static detail view */}
      <PipelineRunReportModal
        visible={reportModalVisible}
        projectId={projectId}
        onClose={() => setReportModalVisible(false)}
      />

      {/* 导入测试用例模态框 */}
      <TableModal
        title="Preprocess Test Case"
        visible={isCopyModalVisible}
        onCancel={() => setIsCopyModalVisible(false)}
        onSure={handleImportTestCase}
      />

      {/* 导入确认模态框 */}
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

      {/* Breaking Changes Modal */}
      <BreakingChangesModal
        title="Upload Breaking Changes List"
        visible={isBreakingChangesModalVisible}
        onCancel={() => setIsBreakingChangesModalVisible(false)}
        onSure={handleImportBreakingChanges}
      />

      {/* PRD上传模态框 */}
      <Modal
        title="Upload PRD"
        open={isPrdModalVisible}
        onCancel={() => {
          setIsPrdModalVisible(false);
          setSelectedTestPhases([]);
          setUploadedFile(null);
        }}
        width={600}
        footer={
          <div style={{ display: 'flex', justifyContent: 'space-between', padding: '16px 0' }}>
            <button
              style={{
                padding: '8px 24px',
                border: '1px solid #ADAFAF',
                borderRadius: '13px',
                backgroundColor: '#fff',
                color: '#2F3133',
                cursor: 'pointer',
                fontSize: '14px'
              }}
              onClick={() => {
                setIsPrdModalVisible(false);
                setSelectedTestPhases([]);
                setUploadedFile(null);
              }}
            >
              Cancel
            </button>
            <button
              style={{
                padding: '8px 24px',
                border: 'none',
                borderRadius: '13px',
                background: 'var(--oneforma-gradient)',
                color: '#fff',
                cursor: 'pointer',
                fontSize: '14px',
                fontWeight: 'bold',
              }}
              onClick={handlePrdUploadConfirm}
              disabled={prdUploading}
            >
              {prdUploading ? 'Uploading...' : 'Confirm'}
            </button>
          </div>
        }
      >
        <div style={{ marginBottom: 16 }}>
          <div style={{ marginBottom: 8 }}><span style={{ color: '#ff4d4f' }}>*</span>Required</div>
          <div style={{ marginBottom: 8, fontWeight: 'bold' }}><span style={{ color: '#ff4d4f' }}>*</span>PRD File</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <div style={{
              flex: 1,
              padding: '8px 12px',
              border: '1px solid #d9d9d9',
              borderRadius: '6px',
              backgroundColor: '#f5f5f5',
              color: uploadedFile ? '#000' : '#999'
            }}>
              {uploadedFile ? uploadedFile.name : 'No file selected'}
            </div>
            <Upload {...prdUploadProps}>
              <div style={{
                padding: '8px 16px',
                background: 'var(--oneforma-gradient)',
                boxShadow: '0px 4px 10px 0px rgba(0, 0, 0, 0.2)',
                color: 'white',
                borderRadius: '20px',
                cursor: 'pointer',
                width: '110px',
                textAlign: 'center',
              }}>
                File
              </div>
            </Upload>
          </div>
        </div>
        <div>
          <div style={{ marginBottom: 8, fontSize: 14, fontWeight: 'bold' }}><span style={{ color: '#ff4d4f' }}>*</span>What TEST PHASE of test cases?</div>
          <Checkbox.Group
            value={selectedTestPhases}
            onChange={setSelectedTestPhases}
            style={{ display: 'flex', flexDirection: 'column', gap: 8 }}
          >
            <Checkbox value="Unit Testing">Unit Testing</Checkbox>
            <Checkbox value="Integration Testing">Integration Testing</Checkbox>
            <Checkbox value="System Testing">System Testing</Checkbox>
            <Checkbox value="Acceptance Testing">Acceptance Testing</Checkbox>
          </Checkbox.Group>
        </div>
      </Modal>

      <CustomModalProcess
        visible={processModalVisible}
        title="Processing"
        content=""
        buttonText='Go to Preprocessing Page'
        onConfirm={handleProcessConfirm}
      />

      {/* 爬取确认弹窗 */}
      <Modal
        title="Confirm Crawling"
        open={isCrawlConfirmModalVisible}
        onCancel={() => setIsCrawlConfirmModalVisible(false)}
        onOk={handleConfirmCrawling}
        okText="Confirm"
        cancelText="Cancel"
        okButtonProps={{
          style: {
            background: 'var(--oneforma-gradient)',
            border: 'none',
            borderRadius: '13px',
            color: '#fff',
            fontWeight: 'bold',
          }
        }}
        cancelButtonProps={{
          style: {
            border: '1px solid #ADAFAF',
            borderRadius: '13px',
            color: '#2F3133',
          }
        }}
      >
        <div style={{ padding: '20px 0' }}>
          <p style={{ fontSize: '16px', lineHeight: '1.5' }}>
            This crawling process takes a long time, it is recommended to start crawling after 18:00.
          </p>
          <p style={{ marginTop: '10px', color: '#666', fontSize: '14px' }}>
            Are you sure you want to start crawling now?
          </p>
        </div>
      </Modal>

      {/* Recrawl Modal */}
      <RecrawlModal
        visible={isRecrawlModalVisible}
        onCancel={() => setIsRecrawlModalVisible(false)}
        projectId={projectId}
      />

      {/* Edit Modal */}
      <Modal
        title={<span style={{ fontWeight: 'bold' }}>Edit</span>}
        open={isEditModalVisible}
        onCancel={handleCloseEditModal}
        onOk={handleSubmitEdit}
        okText="Confirm"
        cancelText="Cancel"
        okButtonProps={{
          style: {
            background: 'var(--oneforma-gradient)',
            border: 'none',
            borderRadius: '13px',
            color: '#fff',
            fontWeight: 'bold',
          }
        }}
        cancelButtonProps={{
          style: {
            border: '1px solid #ADAFAF',
            borderRadius: '13px',
            color: '#2F3133',
          }
        }}
      >
        <div style={{ padding: '20px 0' }}>
          <div style={{ marginBottom: 8, fontSize: 14 }}><span style={{ color: '#ff4d4f' }}>*</span>Required</div>
          <div style={{ marginBottom: 16 }}>
            <div style={{ marginBottom: 8, fontWeight: 'bold', fontSize: '16px' }}><span style={{ color: '#ff4d4f' }}>*</span>Name</div>
            <Input
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              placeholder="Enter name"
              style={{ borderRadius: '8px' }}
            />
          </div>
        </div>
      </Modal>

      <Tour
        open={tourOpen}
        onClose={() => {
          setTourOpen(false);
          localStorage.setItem('hasSeenHomeTour', 'true');
        }}
        onFinish={() => {
          setTourOpen(false);
          localStorage.setItem('hasSeenHomeTour', 'true');
        }}
        steps={[
          {
            title: 'Welcome',
            description: 'Welcome to the AI Testing Platform! Start your testing journey here.',
            target: welcomeBannerRef.current ? () => welcomeBannerRef.current! : undefined,
          },
          {
            title: 'Assembly Line',
            description: 'Upload → Library → Suite → Batch Run. Follow the pipeline to manage your tests.',
            target: assemblyLineRef.current ? () => assemblyLineRef.current! : undefined,
          },
          {
            title: 'Get Started',
            description: 'Upload your first test cases, or try a sample Suite to get started.',
            target: importCardsRef.current ? () => importCardsRef.current! : undefined,
          },
        ]}
      />

    </div>
  );
};

export default Home;