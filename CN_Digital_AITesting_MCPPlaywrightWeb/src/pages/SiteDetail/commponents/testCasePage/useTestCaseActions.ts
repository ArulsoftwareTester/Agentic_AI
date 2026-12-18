import { useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from 'react-query';
import { message } from 'antd';
import * as XLSX from 'xlsx';
import type { suiteDetail } from '@/types/suite';
import type { FieldConfig } from '@/types/field';
import {
  deleteTestCase,
  lockTestCaseQuery,
  unLock,
  saveAccountCreate,
  getLibraryGet,
  getAccount,
  addTestCaseToSuiteFromLibrary,
  getTestCaseRunResult,
} from '@/api/projectApi';
import {
  buildGroupPageUrl,
  buildSuiteUrl,
} from '@/utils/routeContext';

import type { useStepEditor } from './useStepEditor';
import type { useRunMonitor } from './useRunMonitor';

// Mirror of DrawerFormValues in testCasePage.tsx — used to type the
// settings drawer initialValues setter.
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

export interface UseTestCaseActionsParams {
  formValues: suiteDetail;
  setFormValues: React.Dispatch<React.SetStateAction<suiteDetail>>;
  detail: suiteDetail;
  stepEditor: ReturnType<typeof useStepEditor>;
  runMonitor: ReturnType<typeof useRunMonitor>;
  recordingEnabled: boolean;
  setRecordingEnabled: React.Dispatch<React.SetStateAction<boolean>>;
  refreshPage: () => void;
  navigate: ReturnType<typeof useNavigate>;
  currentSuiteId?: string;
  currentEnvironmentId?: string;
  testCaseId?: string;
  setIsModalOpen: React.Dispatch<React.SetStateAction<boolean>>;
  setSettingsDrawerVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setIsBatchModalVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setConfirmModalVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setViewModalVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setWriteBackModalVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setIsTableModalVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setIsMCPToolsModalVisible: React.Dispatch<React.SetStateAction<boolean>>;
  setDrawerInitialValues: React.Dispatch<React.SetStateAction<Partial<DrawerFormValues>>>;
  setBatchFormValues: React.Dispatch<React.SetStateAction<{ libraryIds: string[] }>>;
  batchFormValues: { libraryIds: string[] };
  setOriginalTestCaseData: React.Dispatch<React.SetStateAction<any>>;
  setNeedsRefresh: React.Dispatch<React.SetStateAction<boolean>>;
  suiteOptions?: { value: string; label: string }[];
  originalTestCaseData: any;
  getSelectedProject: () => string | number;
}

export function useTestCaseActions(params: UseTestCaseActionsParams) {
  const {
    formValues,
    setFormValues,
    detail,
    stepEditor,
    runMonitor,
    setRecordingEnabled,
    refreshPage,
    navigate,
    currentSuiteId,
    currentEnvironmentId,
    testCaseId,
    setIsModalOpen,
    setSettingsDrawerVisible,
    setIsBatchModalVisible,
    setConfirmModalVisible,
    setViewModalVisible,
    setWriteBackModalVisible,
    setIsTableModalVisible,
    setIsMCPToolsModalVisible,
    setDrawerInitialValues,
    setBatchFormValues,
    batchFormValues,
    suiteOptions,
    originalTestCaseData,
    getSelectedProject,
  } = params;

  const handleExportCaseInfoExcel = () => {
    const info = {
      TestId: (formValues as any).TestId || detail?.TestId || '',
      TestName: (formValues as any).TestName || '', Module: (formValues as any).Module || '',
      Priority: (formValues as any).Priority || '', Role: (formValues as any).Role || '',
      AssociateTestSuite: (formValues as any).AssociateTestSuite || '',
      Preconditions: (formValues as any).Preconditions || '',
      ExpectedResult: (formValues as any).ExpectedResult || '',
      TestCaseDetail: (formValues as any).TestCaseDetail || '',
    };
    const fieldMap = [
      { header: 'Test Case ID', key: 'TestId' }, { header: 'Test Case Name', key: 'TestName' },
      { header: 'Associate Test Suite', key: 'AssociateTestSuite' }, { header: 'Module', key: 'Module' },
      { header: 'Priority', key: 'Priority' }, { header: 'Role', key: 'Role' },
      { header: 'Preconditions', key: 'Preconditions' }, { header: 'Expected Result', key: 'ExpectedResult' },
      { header: 'Test Steps', key: 'TestCaseDetail' },
    ];
    const HTML_FIELDS = new Set(['Preconditions', 'ExpectedResult', 'TestCaseDetail']);
    const row: any = {};
    fieldMap.forEach(({ header, key }) => {
      let value: any = (info as any)[key] ?? '';
      if (typeof value === 'string' && HTML_FIELDS.has(key)) { value = value.replace(/<[^>]*>/g, '').replace(/[\n\r]/g, ' '); }
      if (typeof value === 'object' && value !== null) value = JSON.stringify(value);
      row[header] = value;
    });
    const wb = XLSX.utils.book_new();
    const ws = XLSX.utils.json_to_sheet([row]);
    ws['!cols'] = [{ wch: 18 }, { wch: 30 }, { wch: 24 }, { wch: 16 }, { wch: 10 }, { wch: 14 }, { wch: 40 }, { wch: 40 }, { wch: 60 }];
    XLSX.utils.book_append_sheet(wb, ws, 'Test case info');

    const allSteps = stepEditor.getAllSteps();
    if (allSteps && allSteps.length > 0) {
      const stepsData = allSteps.map((step: any, index: number) => ({
        'Action': `${index + 1}. ${step.action?.replace(/<[^>]*>/g, '').replace(/[\n\r]/g, ' ') || ''}`,
        'Parameter': step.parameter?.replace(/<[^>]*>/g, '').replace(/[\n\r]/g, ' ') || '',
        'Expected': step.expectation?.replace(/<[^>]*>/g, '').replace(/[\n\r]/g, ' ') || '',
      }));
      const stepsWs = XLSX.utils.json_to_sheet(stepsData);
      stepsWs['!cols'] = [{ wch: 70 }, { wch: 40 }, { wch: 50 }];
      XLSX.utils.book_append_sheet(wb, stepsWs, 'Standardization Test Case');
    }

    const safeId = String(info.TestId || 'testcase').replace(/[^\w.-]+/g, '_');
    XLSX.writeFile(wb, `test_case_info_${safeId}_${Date.now()}.xlsx`);
  };

  const { refetch: refetchTestSuites } = useQuery('LibraryGet', async () => {
    const response = await getLibraryGet({ PageSize: 50, PageIndex: 1, Sort: "id", SortType: "desc", TotalCount: 0, ProjectId: detail.ProjectId, Name: "" });
    return response.data;
  });

  const handleSettingsSave = async (values: any) => {
    try {
      const apiValues = {
        Id: values.id || '',
        URL: values.url || '',
        Role: values.role || '',
        SiteMap: values.sitemap || '',
        SiteMapPath: values.siteMapPath || '',
        AccountName: values.accountName || '',
        Password: values.password || '',
        LibraryId: detail.LibraryId || '',
      };
      const response = await saveAccountCreate(apiValues);
      if (response.data && response.data.Tag === 1) { message.success('Settings saved successfully'); refetchTestSuites(); }
      else { message.error('Failed to save settings'); }
    } catch (error: any) { console.error('Failed to save settings:', error); message.error(error.message || 'Failed to save settings, please retry'); }
  };

  const handleBatchAddToSuite = async (values: any) => {
    const res = await addTestCaseToSuiteFromLibrary({ TestCaseIds: [detail.Id], TargetSuiteId: values.libraryIds });
    if (res?.data.Tag !== 1) { throw new Error(res.data.message || '添加测试用例失败'); }
    message.success('Operation successful');
    refreshPage();
    setIsBatchModalVisible(false);
  };

  const getBatchFormFields = (): FieldConfig[] => {
    return [{ name: "libraryIds", label: "Test Case Suite", type: "selectMultiple", placeholder: "Please select test case suites", rules: [{ required: true, message: "Please select at least one test case suite" }], options: suiteOptions }];
  };

  const handleSaveData = async (dataToSave?: any) => {
    try {
      const mergedData = dataToSave ? { ...formValues, ...dataToSave } : formValues;
      if (dataToSave) { setFormValues({ ...formValues, ...dataToSave }); }
      const res = await runMonitor.saveTestCaseSteps();
      if (res?.data?.Data) {
        message.success("Saved successfully");
        const saveDataOther = { ...mergedData, NewCreate: 1 };
        if (!dataToSave) { setFormValues(saveDataOther); }
        // P-Fix-SaveDeletedStepReappear: do NOT call refreshPage() here.
        // Root cause: refreshPage() is fire-and-forget and triggers
        // fetchDetail → setRunDetail → useEffect[runDetail] which OVERWRITES
        // selectTestCases[0].TestStepComplete with DB data. When refreshPage
        // reads RunHistory.TestStepComplete (which may be stale due to the
        // concurrent syncVariablesFromSteps + createOrUpdateTest writes inside
        // saveTestCaseSteps), the stale 8-step value overwrites the user's
        // edited 7-step state. The next save (e.g., Run Standard's internal
        // saveTestCaseSteps call) then sends the stale 8-step state, causing
        // deleted steps to reappear.
        // Fix: skip refreshPage; saveTestCaseSteps already wrote user edits to
        // DB, and selectTestCases holds the authoritative user-edited state.
        // Lock status is still refreshed below via refreshStepLockStatus().
        // Q2 Refresh Fix: Save may have triggered server-side cascade unlock of Lock
        // records (when step content changed). Refresh stepLockStatus so both left
        // panel (RunMonitor lock count badge) and right panel (StepEditor per-step
        // lock indicators) reflect the updated lock state without manual page reload.
        await runMonitor.refreshStepLockStatus();
        return true;
      } else {
        const errorMsg = res?.data?.Message || "Save failed";
        if (errorMsg.includes('conflicts with an existing variable') || errorMsg.includes('is duplicated')) { message.error(errorMsg, 5); }
        else { message.error(errorMsg); }
        return false;
      }
    } catch (error) { console.error('Save failed:', error); message.error('Save failed, please retry'); return false; }
  };

  const handleDelete = async () => {
    const res = await deleteTestCase({ TestCaseId: detail.Id });
    if (res.data && res.data.Tag == 1) { message.success('Deleted successfully'); goBackPage(); }
    else { message.error(res.data?.Message || 'Delete failed'); }
  };

  const goBackPage = () => {
    navigate(buildSuiteUrl({
      projectId: getSelectedProject(),
      suiteId: currentSuiteId,
      environmentId: currentEnvironmentId || runMonitor.environmentId,
    }));
  };

  const handleConfirm = async (type: string) => {
    detail.RunResult = 3;
    if (type == 'Run') { runMonitor.handleRunFromStart(); }
    if (type == 'Save') { await handleSaveData(); }
    if (type == 'forceRun') { setRecordingEnabled(false); runMonitor.handleForceRun(); }
    if (type == 'delete') { setIsModalOpen(true); }
    if (type == 'lock') {
      if (!currentSuiteId) { message.error('suiteId is required'); return; }
      const res = await lockTestCaseQuery({ testCaseId: detail.Id, environmentId: runMonitor.environmentId, suiteId: currentSuiteId });
      if (res.data && res.data.Tag == 1) { message.success('Locked successfully'); refreshPage(); await runMonitor.refreshStepLockStatus(); }
      else { message.error(res.data?.Message || 'Lock failed'); }
    }
    if (type == 'unlock') {
      if (!currentSuiteId) { message.error('suiteId is required'); return; }
      const res = await unLock({ testCaseId: detail.Id, environmentId: runMonitor.environmentId, suiteId: currentSuiteId });
      if (res.data && res.data.Tag == 1) {
        await runMonitor.refreshStepLockStatus();
        refreshPage();
        if (detail.Id && runMonitor.environmentId) {
          const runRes = await getTestCaseRunResult({ TestCaseId: detail.Id, environmentId: runMonitor.environmentId });
          if (runRes.data?.Data) { runMonitor.setAiAndUserMessage(runRes.data.Data); }
        }
        message.success('Unlocked successfully');
      } else { message.error(res.data?.Message || 'Unlock failed'); }
    }
    if (type == 'set') {
      const res = await getAccount({ libraryId: detail.LibraryId });
      let data = res.data.Data;
      setDrawerInitialValues({
        id: data?.LibraryId || '', name: data?.AccountName || '', projectId: detail.ProjectId || '',
        url: data?.URL || '', role: data?.Role || '', sitemap: data?.SiteMap || '',
        accountName: data?.AccountName || '', password: data?.Password || '',
      });
      setSettingsDrawerVisible(true);
    }
    if (type == 'associate') {
      setBatchFormValues({ ...batchFormValues, libraryIds: String(formValues.AssociateTestSuite || "").split(",") });
      setIsBatchModalVisible(true);
    }
    if (type == 'optimize') {
      setConfirmModalVisible(true);
      stepEditor.setSelectTestCase(originalTestCaseData || {
        Id: detail.Id, TestId: detail.TestId, TestName: detail.TestName, Module: detail.Module,
        Priority: detail.Priority, TestCaseDetail: detail.TestCaseDetail, ExpectedResult: detail.ExpectedResult,
        TestPhase: detail.TestPhase, Preconditions: detail.Preconditions, Role: detail.Role
      });
    }
    if (type == 'viewOriginal') { setViewModalVisible(true); }
    if (type == 'writeBack') { setWriteBackModalVisible(true); }
    if (type == 'Group') { setIsModalOpen(true); }
    if (type == 'configuration') {
      navigate(buildGroupPageUrl({
        testCaseId: String(detail.Id || ''),
        projectId: getSelectedProject(),
        suiteId: currentSuiteId,
        environmentId: currentEnvironmentId || runMonitor.environmentId,
      }));
    }
    if (type == 'intent') { navigate(`/intent?testCaseId=${testCaseId}`); }
  };

  const handleExportStandard = useCallback(() => {
    const steps = runMonitor.displaySteps;
    if (!steps || steps.length === 0) {
      message.warning('No steps to export');
      return;
    }
    // P-ExportStandard: drop the Expected field from the standard export per user request.
    // Each exported line keeps step number + action + (optional) Param only.
    const lines = steps.map((s: any) =>
      `Step ${s.step_no}: ${s.action || ''}${s.parameter ? ` | Param: ${s.parameter}` : ''}`
    );
    const header = `TestCase: ${detail?.TestName || 'Unknown'} (ID: ${detail?.Id || 'N/A'})\n` +
      `Exported: ${new Date().toLocaleString()}\n` +
      `${'='.repeat(60)}\n`;
    const content = header + lines.join('\n');
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `TestCase_${detail?.Id || 'unknown'}_${new Date().toISOString().slice(0, 10).replace(/-/g, '')}.txt`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    message.success(`Exported ${steps.length} steps to text file`);
  }, [runMonitor.displaySteps, detail]);

  const handleInputChange = (field: keyof suiteDetail, value: string | number) => {
    setFormValues((prev: any) => ({ ...prev, [field]: value }));
  };

  const handleConfirmModalClose = () => {
    setConfirmModalVisible(false);
    stepEditor.setSelectTestCase({ Id: null, Tag: null, TestStepComplete: null });
  };

  const handleViewModalClose = () => { setViewModalVisible(false); };
  const handleTableModalClose = () => { setIsTableModalVisible(false); };
  const handleMCPToolsModalCancel = () => { setIsMCPToolsModalVisible(false); };

  return {
    handleExportCaseInfoExcel,
    handleSettingsSave,
    handleBatchAddToSuite,
    getBatchFormFields,
    handleSaveData,
    handleDelete,
    goBackPage,
    handleConfirm,
    handleExportStandard,
    handleInputChange,
    handleConfirmModalClose,
    handleViewModalClose,
    handleTableModalClose,
    handleMCPToolsModalCancel,
  };
}
