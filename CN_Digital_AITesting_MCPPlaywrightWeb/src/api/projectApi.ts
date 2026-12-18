import axiosInstance, { mcpAxiosInstance } from './axiosInstance';
import type { Response } from '@/types/api';
import type { RunResultVO } from '@/types/suite';

// 获取项目列表
export const getProjectList = () => {
  return axiosInstance.get('/Project/Get');

};

// Library节点-获取左侧列表接口
export const getLibraryGet = (params: any) => {
  return axiosInstance.post('/Library/GetList', params);
};

// UI drift visibility: request payload for the Library case list
// (POST /TestCase/GetTestCasePageList). uiDriftStatus is optional —
// "drifted" (UI updated) or "not_drifted" (not updated).
export interface TestCasePageListRequest {
  pageSize?: number;
  pageIndex?: number;
  sort?: string;
  sortType?: string;
  totalCount?: number;
  testCaseIds?: string[];
  projectId?: string;
  suiteId?: string;
  testId?: string;
  libraryId?: string;
  testCaseName?: string;
  module?: string;
  priority?: string;
  status?: string;
  testDateStart?: string;
  testDateEnd?: string;
  runStatus?: string[];
  version?: string;
  mapType?: number | undefined;
  teststep?: string;
  testCaseId?: string;
  testDate?: Date[] | null;
  /** Case tag filter (substring match). e.g. "ui-drift" lists drift-generated review-required smoke cases. */
  tag?: string;
  /** UI drift verdict filter (spec: versioned-baseline-drift-triage):
   *  "changed" | "unchanged" | "not_checked". Legacy "drifted" is mapped to
   *  "changed" by the backend on read. */
  uiDriftStatus?: '' | 'not_checked' | 'changed' | 'unchanged' | 'drifted';
  /** Baseline version the drift verdict targets (e.g. "v1.2"). Empty = all. */
  driftBaselineVersion?: string;
  /** Role-permission handling status filter (spec: role-permission-handling-
   *  and-case-dualization Task 2.1): "role_wall" | "role_privileged" |
   *  "needs_human" | "pending" (medium-confidence privileged clones awaiting
   *  confirmation — backend derives it from RoleHandleDetail). Empty/undefined
   *  = no filter. */
  roleHandleStatus?: 'role_wall' | 'role_privileged' | 'needs_human' | 'pending';
}

// UI drift visibility: one DOM census batch row (GET /TestCase/GetDomCensusBatches).
export interface DomCensusBatchItem {
  BatchId: string;
  ProbeTime: string;
  ItemCount: number;
  /** Versioned baseline stamp (spec: versioned-baseline-drift-triage). Older
   *  pre-migration batches may return an empty string. Since the version
   *  master revision this is the stable VersionCode proxy key. */
  BaselineVersion?: string;
  /** Version master (master-data revision): stable proxy code (same value as
   *  BaselineVersion) and the formal version name resolved from
   *  DriftVersionMasterEntity (empty when unstamped / unnamed). */
  VersionCode?: string;
  VersionName?: string;
}

// GET /TestCase/GetDomCensusBatches?projectId={id}&top={n} — latest batches, newest first.
export const getDomCensusBatches = (
  params: { projectId: string; top?: number }
): Promise<{ data: Response<DomCensusBatchItem[]> }> => {
  return axiosInstance.get('/TestCase/GetDomCensusBatches', { params });
};

// Library节点-获取表格数据
export const getLibraryTable = (params: TestCasePageListRequest) => {
  return axiosInstance.post('/TestCase/GetTestCasePageList', params);
};

// UI drift visibility: per-project counts of drifted / not-drifted test cases.
export interface UiDriftStatusCount {
  Drifted: number;
  NotDrifted: number;
}

// GET /TestCase/GetUiDriftStatusCount?projectId={id}
export const getUiDriftStatusCount = (params: { projectId: string }): Promise<{ data: Response<UiDriftStatusCount> }> => {
  return axiosInstance.get('/TestCase/GetUiDriftStatusCount', { params });
};

// One page-level drift report row (GET /TestCase/GetUiDriftReports) — the
// "why" behind drifted verdicts, persisted by the last census diff.
export interface UiDriftReportItem {
  Id: string;
  ProjectId: string;
  BatchIdPrev: string;
  BatchIdLatest: string;
  /** Logical page name where the change was detected. */
  PageName: string;
  /** Label of the changed element. */
  ElementLabel: string;
  /** "Added" | "Removed" | "Changed". */
  ChangeType: string;
  /** Human-readable change description. */
  Detail: string;
  DetectedAt: string;
  VersionPrev?: string;
  VersionLatest?: string;
}

// GET /TestCase/GetUiDriftReports?projectId={id}&top={n} — latest page-level
// change reasons, newest diff first. Read-only: never triggers a re-probe.
export const getUiDriftReports = (
  params: { projectId: string; top?: number }
): Promise<{ data: Response<UiDriftReportItem[]> }> => {
  return axiosInstance.get('/TestCase/GetUiDriftReports', { params });
};

export const getSuitTable = (params: any) => {
  return axiosInstance.post('/TestCase/GetSuiteTestCasePageList', params);
};

// Library节点-删除表格数据
export const deleteLibraryTable = (params: any) => {
  return axiosInstance.get('/Library/DeleteLibraryTestCase', { params });
};

// Library节点-拷贝功能
export const copyLibraryTable = (params: any) => {
  return axiosInstance.get('/Library/LibraryTestCaseCopyTo', { params });
};

// Library节点-移动功能
export const moveLibraryTable = (params: any) => {
  return axiosInstance.get('/Library/LibraryTestCaseMoveTo', { params });
};

// Library节点-左侧列表新增或者修改
export const createLibraryTable = (params: any) => {
  return axiosInstance.post('/Library/CreateOrUpdate', params);
};

// Library节点-batch功能
export const addLibraryTable = (params: any) => {
  return axiosInstance.get('/Library/AddTestCaseToLibraryFromSuite', { params });
};



// 获取Suite
export const getSuiteGet = () => {
  return axiosInstance.get('/Suite/Get');
};

// 获取首页Suite list
export const getSuiteList = (params: any) => {
  return axiosInstance.post('/Suite/GetSuiteList', params);
};

// 上传文件
export const uploadTestCase = (params: any) => {
  return axiosInstance.post('/TestCase/UploadTestCase', params);
};

// 确认导入当前批次
export const importBatchTestCase = (params: any) => {
  return axiosInstance.post('/TestCase/MakeSureImportBatchTestCase', null, { params });
};

// 下载导入模板
export const downLoadTemplate = () => {
  return axiosInstance.get('/TestCase/DownLoadTemplate');
};

// 创建文件
export const createOrUpadteProject = (params: any) => {
  return axiosInstance.post('/Project/CreateOrUpdate', params);
};

// 删除文件
export const deleteProject = (params: any) => {
  return axiosInstance.post('/Project/Delete', null, { params });
};
// 获取suite表格数据
export const getSuiteTable = (params: any) => {
  return axiosInstance.post('/Suite/GetList', params);
};

// 删除suite左侧列表
export const deleteSuiteLeftList = (params: any) => {
  return axiosInstance.post('/Suite/DeleteSuite', null, { params });
}

// suite中setting设置
export const createSuiteUpdate = (params: any) => {
  return axiosInstance.post('/Suite/CreateOrUpdate', params);
};

// 文件下载
// export const downloadFile = (params: any) => {
//   return axiosInstance.get('/File/DownloadFile',  { params });
// }


export const downloadFile = (params: { filePath: string }) => {
  return axiosInstance.get('/File/DownloadFile', {
    params, // GET 参数
    responseType: 'blob', // 关键：强制响应为 Blob 格式
  });
};

//  case运行批次 多条
export const createTestCaseRunBatch = (params: any): Promise<{ data: Response<RunResultVO> }> => {
  return axiosInstance.post('/TestCase/CreateTestCaseRunBatch', params);
};


// 锁定test case运行批次
export const lockTestCaseQuery = (params: any) => {
  return axiosInstance.post('/TestCase/LockTestCaseQuery', null, { params });
}

// 根据Id获取test case  详情
export const getTestcase = (params: any) => {
  return axiosInstance.get('/Suite/GetTestcase', { params });
}

//修改
export const createOrUpdateTestcase = (params: any) => {
  return axiosInstance.post('/Suite/CreateOrUpdateTestcase', params);
}

//删除
export const deleteSuite = (params: any) => {
  return axiosInstance.post('/Suite/Delete', params);
}

//获取当前testcase的每一步运行详情
export const getTestCaseRunBatchDetailList = (params: any) => {
  return axiosInstance.get('/TestCaseRunResult/GetTestCaseRunResult', { params });
}


// (Suit页面)添加或修改test case suite 中setting内容 /Suite/Create0rUpdate
export const suiteCreate = (params: any) => {
  return axiosInstance.post('/Suite/CreateOrUpdate', params);
}

// 删除library左侧节点
export const deleteLibrary = (params: any) => {
  return axiosInstance.post('/Library/DeleteLibrary', null, { params });
}


// (Library)添加或修改
export const libraryCreate = (params: any) => {
  return axiosInstance.post('/Library/CreateOrUpdate', params);
}

// 根据Id获取test case  详情
export const getTestcaseDetail = (params: any) => {
  // 部分场景下后端 Tag≠1 仍返回 Data；由调用方按 Data 判断，避免详情页整页被拦截成「操作失败」
  return axiosInstance.get('/TestCase/GetTestcase', { params, skipTagValidation: true });
}
// Fetch the raw standardized steps JSON (decoded TestCase.TestStepComplete).
// Fix A: after harness success the StepEditor reloads steps from DB instead of
// staying on stale run-result steps.
export const getTestCaseStepsJson = (params: any) => {
  return axiosInstance.get('/TestCase/GetTestCaseStepsJson', { params, skipTagValidation: true });
}
//获取运行结果
export const getTestCaseRunResult = (params: any) => {
  // 无运行记录等情况下常见 Tag≠1；仍可能有 Data，交由页面按 Data 展示占位状态
  return axiosInstance.get('/TestCaseRunResult/GetTestCaseRunResult', { params, skipTagValidation: true });
}


//（Suit页面）下载test case 的可执行脚本
export const downLoadTestCaseQuery = (params: any) => {
  const { environmentId, envirmentId, ...rest } = params;
  const resolvedEnvironmentId = environmentId ?? envirmentId;
  return axiosInstance.get('/TestCase/DownLoadTestCaseQuery', {
    params: {
      ...rest,
      environmentId: resolvedEnvironmentId,
      envirmentId: resolvedEnvironmentId,
    },
  });
}

//单独运行某一条
export const createTestCaseRun = (params: any): Promise<{ data: Response<RunResultVO> }> => {
  return axiosInstance.post('/TestCase/CreateTestCaseRun', null, { params });
}
//修改
export const createOrUpdateTest = (params: any) => {
  return axiosInstance.post('/TestCase/CreateOrUpdateTestcase', params);
}

export const SaveOptimizedTestCase = (params: any) => {
  return axiosInstance.post('/CaseArchive/SaveOptimizedTestCase', params);
}



//monitor 页面 run
export const createTestCaseMonitorRun = (params: any): Promise<{ data: Response<RunResultVO> }> => {
  return axiosInstance.post('/TestCase/CreateTestCaseMonitorRun', null, { params });
}

/**
 * Run From Start with Recording enabled.
 * enableRecording=true 通知后端在 step 失败/暂停时进入 Recording 状态。
 */
export const createTestCaseMonitorRunWithRecording = (params: any): Promise<{ data: Response<RunResultVO> }> => {
  return axiosInstance.post('/TestCase/CreateTestCaseMonitorRun', null, { params: { ...params, enableRecording: true } });
}



// 从Library将Test case添加到suite
export const addTestCaseToSuiteFromLibrary = (params: any) => {
  return axiosInstance.post('/TestCase/AddTestCaseToSuiteFromLibrary', params);
}

// Library 删除测试用例
export const deleteTestCase = (params: any) => {
  return axiosInstance.post('/TestCase/DeleteTestCase', null, { params });
}
// suite 删除测试用例
export const suiteDeleteTestCase = (params: any) => {
  return axiosInstance.post('/TestCase/DelSuite', null, { params });
}

// 根据library获取具体详情
export const getAccount = (params: any) => {
  return axiosInstance.get('/TestAccount/GetAccount', { params });
}


// 保存library编辑
export const saveAccountCreate = (params: any) => {
  return axiosInstance.post('/TestAccount/Create', params);
}

// 获取消息队列
export const gestSuiteetTestCaseQueueList = (params: any) => {
  return axiosInstance.get('/TestCase/GetTestCaseQueueList', { params });
}

// Task 11: 获取所有Suite下正在运行的用例 (RunStatus=2)，用于Suite首页"实时运行"卡片
export const getLiveRuns = () => {
  return axiosInstance.get('/TestCase/GetLiveRuns', { silent: true } as any);
}

// 解锁功能
export const unLock = (params: any) => {
  return axiosInstance.post('/TestCase/UnlockTestCaseQuery', null, { params });
}


// 设置自动步骤锁定开关
export const setAutoStepLock = (params: any) => {
  return axiosInstance.post('/TestCase/SetAutoStepLock', params);
}
// 级联解锁指定步骤
export const unlockStep = (params: any) => {
  return axiosInstance.post('/TestCase/UnlockStep', params);
}
// 获取步骤锁定状态
export const getStepLockStatus = (params: any) => {
  return axiosInstance.get('/TestCase/GetStepLockStatus', { params });
}

// 取消运行
export const cancelRunTestcase = (params: any) => {
  return axiosInstance.post('/TestCase/CancelRunTestcase', params);
}

//（Suit页面）获取testcase 列表
export const getTestCasePageList = (params: any) => {
  return axiosInstance.post('/TestCase/GetTestCasePageList', params);
}


export const createTestCaseStandardRun = (params: any): Promise<{ data: Response<RunResultVO> }> => {
  return axiosInstance.post('/TestCase/CreateTestCaseStandardRun', params);
}

export const importPRD = (params: any) => {
  return axiosInstance.post('/TestCase/MakeSureImportTestCases', params);
}

// BreakingChange相关API接口
// 上传文件接口
export const uploadBreakingChange = (params: any) => {
  return axiosInstance.post('BreakingChange/UploadBreakingChange', params);
}

// 确认导入数据
export const saveFormJson = (params: any) => {
  return axiosInstance.post('BreakingChange/SaveFormJson', params);
}

// 获取所有版本号
export const getVersionList = (params: any) => {
  return axiosInstance.get('BreakingChange/GetVersionList', { params });
}

// 获取统计结果 (Library页面)
export const getBreakingChangeStatistics = (params: any) => {
  return axiosInstance.get('BreakingChange/GetBreakingChangeStatistics', { params });
}

// 下载模板接口
export const downloadTemplate = () => {
  return axiosInstance.get('BreakingChange/DownLoadTemplate');
}

// 删除该版本下的所有BreakingChange
export const deleteFormModuleAndVersion = (params: any) => {
  return axiosInstance.post('BreakingChange/DeleteFormModuleAndVersion', null, { params });
}

// Apply按钮
export const applyTestCase = (params: any) => {
  return axiosInstance.post('/TestCase/Apply', params);
}

// 保存草稿
export const saveTestCaseDraft = (params: any) => {
  return axiosInstance.post('/TestCase/SaveDraft', params);
}

// 点击按钮后的弹出窗内容
export const getTestCaseByBreakingChangeId = (params: any) => {
  return axiosInstance.get('/TestCase/GetTestCaseByBreakingChangeId', { params });
}

// 获取历史版本数据
export const GetHistoryList = (params: any) => {
  return axiosInstance.get('BreakingChange/GetHistoryList', { params });
}

// 查询所有历史版本号版本号
export const GetHistoryVersionList = (params: any) => {
  return axiosInstance.get('BreakingChange/GetHistoryVersionList', { params });
}



//根据breaking change id 获取关联的testcase和breaking详情
export const GetTestCaseByBreakingChangeId = (params: any) => {
  return axiosInstance.get('/TestCase/GetTestCaseByBreakingChangeId', { params });
}

//Apply
export const TestCaseApply = (params: any) => {
  return axiosInstance.post('/TestCase/Apply', params);
}

//保存草稿
export const TestCaseSaveDraft = (params: any) => {
  return axiosInstance.post('TestCase/SaveDraft', params);
}

// BreakingChange 上传成功后确认导入 
export const ConfirmImportBreakingChange = (params: any) => {
  return axiosInstance.post('BreakingChange/ConfirmImportBreakingChange', params);
}



//分页查询账号信息
export const GetPageListJsonAgentAccountSecret = (params: any) => {
  return axiosInstance.get('AgentAccountSecret/GetPageListJson', { params });
}

//查询单个账号信息
export const GetFormJsonAgentAccountSecret = (params: any) => {
  return axiosInstance.get('AgentAccountSecret/GetFormJson', { params });
}

//增加或更新账号信息
export const SaveFormJsonAgentAccountSecret = (params: any) => {
  return axiosInstance.post('AgentAccountSecret/SaveFormJson', params);
}

//查询账号信息
export const GetListJsonAgentAccountSecret = (params: any) => {
  return axiosInstance.get('AgentAccountSecret/GetListJson', { params });
}

//删除账号信息
export const DeleteFormJsonAgentAccountSecret = (params: any) => {
  return axiosInstance.post(`AgentAccountSecret/DeleteFormJson?ids=${params.ids}`);
}


//分页查询环境信息列表
export const GetPageListJsonEnvironment = (params: any) => {
  return axiosInstance.get('Environment/GetPageListJson', { params });
}
//查询环境信息
export const GetListJsonEnvironment = (params: any) => {
  return axiosInstance.get('Environment/GetListJson', { params });
}

//查询单个环境信息
export const GetFormJsonEnvironment = (params: any) => {
  return axiosInstance.get('Environment/GetFormJson', { params });
}

//增加或更新环境信息
export const SaveFormJsonEnvironment = (params: any) => {
  return axiosInstance.post('Environment/SaveFormJson', params);
}



//删除环境信息
export const DeleteFormJsonEnvironment = (params: any) => {
  return axiosInstance.post(`Environment/DeleteFormJson?ids=${params.ids}`);
}

//breakingChange版本回退功能
export const RollBack = (params: any) => {
  return axiosInstance.post('BreakingChange/RollBack', null, { params });
}

//breakingChange 下载历史数据
// export const DownloadHistory = (params: any) => {
//   return axiosInstance.get('BreakingChange/DownloadHistoryData', { params });
// }
export const DownloadHistory = (params: any) => {
  return axiosInstance.get('BreakingChange/DownloadHistoryData', {
    params,
    responseType: 'blob',
  });
};




//术语库增删改查
export const TerminologyCreateOrUpdate = (params: any) => {
  return axiosInstance.post(`/Terminology/CreateOrUpdate`, params);
}
/** 与 DeleteIntent 相同：POST + query，调用方传扁平对象如 `{ ids: 'a,b' }` */
export const TerminologyDelete = (params: any) => {
  return axiosInstance.post(`/Intent/DeleteIntent`, null, { params });
}
export const TerminologyGet = (params: any) => {
  return axiosInstance.get(`/Terminology/Get`, params);
}
export const TerminologyGetList = (params: any) => {
  return axiosInstance.post(`/Terminology/GetList`, params);
}


// 获取所有测试用例的Module列表
export const GetTestCaseModuleList = (params: any) => {
  return axiosInstance.get('/TestCase/GetTestCaseModuleList', { params });
}

// 根据项目ID获取所有处理批次
export const GetBatchesByProjectId = (params: any) => {
  return axiosInstance.get('/CaseArchive/GetBatchesByProjectId', { params });
}

// (首页)确认预处理测试用例
export const MakeSurePreProcessTestCase = (params: any) => {
  return axiosInstance.post('/TestCase/MakeSurePreProcessTestCase', null, { params });
}

// 跳转预处理列表页接口
export const GetCaseTempByBatchId = (params: any) => {
  return axiosInstance.post('/CaseArchive/GetCaseTempByBatchId', params);
};

// 获取预处理界面顶部汇总信息接口地址
export const GetCaseTempStatusSummary = (params: any) => {
  return axiosInstance.get('/CaseArchive/GetCaseTempStatusSummary', { params });
}

// 预处理界面点击View按钮接口地址
export const GetCaseArchiveByCaseTempId = (params: any) => {
  return axiosInstance.get('/CaseArchive/GetCaseArchiveByCaseTempId', { params });
}

// 预处理界面点击Apply按钮接口地址
export const ApplyBatchToLibrary = (params: any) => {
  return axiosInstance.post('/CaseArchive/ApplyBatchToLibrary', null, { params });
}

// 预处理界面点击Revoke按钮接口地址
export const RevokeBatchFromLibrary = (params: any) => {
  return axiosInstance.post('/CaseArchive/RevokeBatchFromLibrary', null, { params });
}

// （首页）获取SiteAware更新信息
export const GetSiteAwareUpdateOutput = (params: any) => {
  return axiosInstance.get('/TestCase/GetSiteAwareUpdateOutput', { params });
}

// （首页）运行SiteAware
export const SiteAwareRun = (params: any) => {
  return axiosInstance.post('/TestCase/SiteAwareRun', params);
};

// 详情调用AI 工作流优化case
// export const OptimizePostTestCaseToAIAgent = (params: any) => {
//   return axiosInstance.get('/CaseArchive/OptimizePostTestCaseToAIAgent', {params});
// }

export const OptimizePostTestCaseToAIAgent = (params: any) => {
  return axiosInstance.post('/CaseArchive/OptimizePostTestCaseToAIAgent', null, {
    params,
    ...(true ? { silent: true } : {}),
  } as any);
}



// 获取Grab History接口列表
export const GetGrabHistoryList = (params: any) => {
  return axiosInstance.get('/TestCase/GetGrabHistoryPageList', { params });
}

// 从标准步骤同步变量
export const syncVariablesFromSteps = (testCaseId: string, suiteId: string, steps: any[], variableContracts: any, skipCascadeUnlock: boolean = false, environmentId?: string) => {
  return axiosInstance.post('/TestCase/SyncVariablesFromSteps', {
    TestCaseId: testCaseId,
    SuiteId: suiteId,
    EnvironmentId: environmentId,
    Steps: steps,
    VariableContracts: variableContracts ? JSON.stringify(variableContracts) : null,
    SkipCascadeUnlock: skipCascadeUnlock
  });
}

// Phase B: TestCaseVariable contract entry returned by GetContracts.
// variable contracts (parameter, contractType, originalValue) now live in a
// suite-specific TestCaseVariable table; TSC JSON no longer carries them.
export interface TestCaseVariableContract {
  StepNo: number;
  UserVarName: string;
  ContractType: number;
  McpParamName?: string;
  OriginalValue?: string;
  TestCaseNo?: string | null;
}

// Phase B: GET /TestCaseVariable/GetContracts?testCaseId=&suiteId=
// Fetches variable contracts for a (testCaseId, suiteId) pair from the
// TestCaseVariable table. Used to build VariableContracts payloads without
// reading from TSC step.parameter (which is stripped in Phase B).
export const getTestCaseVariableContracts = (testCaseId: string, suiteId: string) => {
  return axiosInstance.get('/TestCaseVariable/GetContracts', {
    params: { testCaseId, suiteId },
  });
}

// Phase B: POST /TestCaseVariable/UpdateContract
// Create or update a single variable contract row by step_no.
// Called by StepEditor when the user edits the parameter or contractType.
export const updateTestCaseVariableContract = (data: {
  TestCaseId: string;
  SuiteId: string;
  step_no: number;
  UserVarName: string;
  ContractType: number;
}) => {
  return axiosInstance.post('/TestCaseVariable/UpdateContract', data);
}

// Phase B: DELETE /TestCaseVariable/DeleteContract?testCaseId=&suiteId=&stepNo=
// Delete a variable contract row by step_no. Called when a step is deleted.
export const deleteTestCaseVariableContract = (testCaseId: string, suiteId: string, stepNo: number) => {
  return axiosInstance.delete('/TestCaseVariable/DeleteContract', {
    params: { testCaseId, suiteId, stepNo },
  });
}

// 获取所有测试用例的Module列表（去重并按字母顺序排列）
export const GetCaseArchiveModuleList = (params: any) => {
  return axiosInstance.get('/CaseArchive/GetCaseArchiveModuleList', { params });
}

// 获取批量运行列表
export const getBatchRunList = (params: any) => {
  return axiosInstance.post('/BatchRun/GetList', params);
};

// Write-back: get preview data for review
export const GetWriteBackPreview = (params: { testCaseId: string; suiteId?: string }) => {
  return axiosInstance.get('/TestCase/GetWriteBackPreview', { params });
};

// Write-back: execute write-back after user confirmation
export const WriteBackStandardSteps = (data: {
  testCaseId: string;
  suiteId?: string;
  targetSteps: string;
  targetTestCaseDetail: string;
  targetExpectedResult: string;
}) => {
  return axiosInstance.post('/TestCase/WriteBackStandardSteps', data);
};

// 获取testphease列表
export const getTestingPhaseList = (params: any) => {
  return axiosInstance.post('/TestingPhase/GetList', { params });
}

//编辑或修改testphease
export const SaveFormTestingPhase = (params: any) => {
  return axiosInstance.post('/TestingPhase/SaveForm', params);
};

// 删除testphease
export const DeleteFormTestingPhase = (testingPhaseId: string) => {
  return axiosInstance.post('/TestingPhase/DeleteForm', testingPhaseId);
}



// 获取所有suite信息，包括根据BatchRunld查询到的suite和该project下的所有suite
export const GetAllSuiteInfo = (params: any) => {
  return axiosInstance.get('/BatchRun/GetAllModuleInfo',{ params });
}

// 保存批量运行（新增 修改）
export const BatchRunSaveForm = (params: any) => {
  return axiosInstance.post('/BatchRun/SaveForm', params);
}


// 新的获取详情接口
export const GetCaseDetailByTestCaseId = (params: any) => {
  return axiosInstance.get('/CaseArchive/GetCaseDetailByTestCaseId', { params });
}

// Generate页面 preprocess按钮
export const SaveCaseArchive = (projectId:any,params: any) => {
  return axiosInstance.post(`/CaseArchive/SaveCaseArchive?projectId=${projectId}`, params );
};


// 批量保存批量运行关系
export const BatchSaveForm = (params: any) => {
  return axiosInstance.post('/BatchRunRelationShip/BatchSaveForm', params);
}

// 取消批量保存运行关系
export const BatchDeleteForm = (params: any) => {
  return axiosInstance.post('/BatchRunRelationShip/DeleteForm', params);
}

// 保存批量运行并选择测试用例
export const SaveFormWithSelectedCases = (params: any) => {
  return axiosInstance.post('/BatchRun/SaveFormWithSelectedCases/SaveFormWithSelectedCases', params);
}

//批量下载套件中锁定状态的测试用例脚本
export const BatchDownloadLockedTestCaseScripts = (params: any) => {
  return axiosInstance.get('/SuiteDetail/BatchDownloadLockedTestCaseScripts', { params });
}

// 获取第三步骤左侧列表数据
export const GetSuiteExecutionStatus = (params: any) => {
  return axiosInstance.post('/SuiteDetail/GetSuiteExecutionStatus', params);
}

// 获取第三步骤右侧表格数据
export const GetLockedTestCasesByBatchRunId = (params: any) => {
  return axiosInstance.get('/SuiteDetail/GetLockedTestCasesByBatchRunId', { params });
}

// 第四步骤 获取头部统计信息
export const GetEntity = (params: any) => {
  return axiosInstance.get('/BatchRun/GetEntity', { params });
}

// 第四步骤获取测试人员信息
export const GetTesterTestStatistics = (params: any) => {
  return axiosInstance.post('/SuiteDetail/GetTesterTestStatistics', params);
}

// 第四步骤 获取分组模块成功失败
export const GetModuleTestCaseStatistics = (params: any) => {
  return axiosInstance.post('/SuiteDetail/GetModuleTestCaseStatistics', params);
}

// 第四步骤 获取问题类型统计
export const GetProblemsResultTopTenStatistics = (params: any) => {
  return axiosInstance.post('/SuiteDetail/GetProblemsResultTopTenStatistics', params);
}

// /SuiteDetail/UpdateTestCaseRequestResolution
export const UpdateTestCaseRequestResolution = (params: any) => {
  return axiosInstance.post('/SuiteDetail/UpdateTestCaseRequestResolution', params);
}

// 根据模块删除批量运行关系
export const DeleteByModule = (params: any) => {
  return axiosInstance.post('/BatchRunRelationShip/DeleteByModule', params);
}


// 导入删除
export const DeleteCaseData = (params: any) => {
  return axiosInstance.post('/TestCase/DeleteCaseData', null, { params });
}

//修改首页Preprocessing的名称
export const UpdateBatchPreprocessingName = (params: any) => {
  return axiosInstance.post('/CaseArchive/UpdateBatchPreprocessingName', null, { params });
}

// 获取问题汇总
export const GetProblemTestCasesByCategory = (params: any) => {
  return axiosInstance.get('/SuiteDetail/GetProblemTestCasesByCategory', { params });
}

// 获取套件测试用例列表(含标准化步骤)
export const GetSuiteTestCasePageListWithTestStep = (params: any) => {
  return axiosInstance.post('/TestCase/GetSuiteTestCasePageListWithTestStep', params);
}

// 分页获取测试组列表
export const GetAllGroupList = (params: any) => {
  return axiosInstance.get('/TestGroup/GetAllGroupList', { params });
}

// 根据caseld和Environmentld查询TestCaseRunHistoryEntity,返回TeststepComplete中parameter不为空的步骤
export const GetTestStepsWithParameter = (params: any) => {
  return axiosInstance.get('/TestGroup/GetTestStepsWithParameter', { params });
}

// 删除测试组
export const DeleteTestGroup = (params: any) => {
  return axiosInstance.post('/TestGroup/DeleteTestGroup', null, { params });
}


// 更新或者新增测试组
export const CreateOrUpdateGroup = (params: any) => {
  return axiosInstance.post('/TestGroup/CreateOrUpdateGroup', params);
}


// 1创建或更新测试组用例映射
export const CreateOrUpdateCaseMapping = (params: any) => {
  return axiosInstance.post('/TestGroup/CreateOrUpdateCaseMapping', params);
}

// 
export const GetCaseMappingList = (params: any) => {
  return axiosInstance.get('/TestGroup/GetCaseMappingList', { params });
}


// 批量添加用例并创建组
export const BatchAddCasesAndCreateGroup = (params: any) => {
  return axiosInstance.post('/TestGroup/BatchAddCasesAndCreateGroup', params);
}

// 删除左侧测试用例接口
export const DeleteCaseMapping = (params: any) => {
  return axiosInstance.post('/TestGroup/DeleteCaseMapping', null, { params });
}


// 获取testSuite表格列表接口（统一端点）
export const GetGroupTestCasePageList = (params: any) => {
  return axiosInstance.post('/TestCase/GetSuiteTestCasePageList', params);
}

// testSuite页面runbatch 
export const CreateTestGroupRunHistory = (params: any) => {
  // 后端要求 POST，但参数走 query string（不走 body）
  return axiosInstance.post('/TestGroup/CreateTestGroupRunHistory', null, { params });
}

// group页面输入保存
export const BatchCreateCaseMapping = (params: any) => {
  return axiosInstance.post('/TestGroup/BatchCreateCaseMapping', params);
}

// Intent 相关接口
export const CreateOrUpdateIntent = (params: any) => {
  return axiosInstance.post('/Intent/CreateOrUpdateIntent', params);
};

export const GetAllIntentList = (params: any) => {
  return axiosInstance.get('/Intent/GetAllIntentList', { params });
};

export const DeleteIntent = (params: any) => {
  return axiosInstance.post('/Intent/DeleteIntent', null, { params });
};

export const BatchCreateOrUpdateIntentMapping = (params: any) => {
  return axiosInstance.post('/Intent/BatchCreateOrUpdateIntentMapping', params);
};

export const DeleteIntentMapping = (params: any) => {
  return axiosInstance.post('/Intent/DeleteIntentMapping', null, { params });
};

export const GetAllIntentMappingList = (params: any) => {
  return axiosInstance.get('/Intent/GetAllIntentMappingList', { params });
};

export const GetIntentWithMappings = (params?: any) => {
  return axiosInstance.get('/Intent/GetIntentWithMappings', { params });
};

//根据用例ID查询绑定的测试组
export const GetGroupsByCaseId = (params: any) => {
  return axiosInstance.get('/TestGroup/GetGroupsByCaseId', { params });
};

//获取所有MCP Tool 列表：
export const GetMCPToolListWithCaseCount = (params: any) => {
  return axiosInstance.get('/MCPTool/GetMCPToolListWithCaseCount', { params });
};

// Sync MCP tools (POST, no params/body)
export const RunMCPToolsUpdateJob = () => {
  return axiosInstance.post<Response<unknown>>('/MCPTool/RunMCPToolsUpdateJob', null);
};

/** mcpToolId 须为 GetMCPToolListWithCaseCount 返回的 Id（与弹窗左侧选中项一致） */
export const GetCasesByMCPToolId = (params: { mcpToolId: string }) => {
  return axiosInstance.get('/MCPTool/GetCasesByMCPToolId', { params });
};

// 根据MCPToolld查询MCPToolScreenshot数据(包含Tool详情)

export const GetMCPToolScreenshotList = (params: any) => {
  return axiosInstance.get('/MCPTool/GetMCPToolScreenshotList', { params });
};

// Upload MCP tool image
export const UploadMCPToolImage = (formData: FormData) => {
  return axiosInstance.post('/MCPTool/UploadMCPToolImage', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

// Add MCP tool screenshot record
export const AddMCPToolScreenshot = (params: any) => {
  return axiosInstance.post('/MCPTool/AddMCPToolScreenshot', params);
};

export const UpdateMCPToolScreenshot = (params: any) => {
  return axiosInstance.post('/MCPTool/UpdateMCPToolScreenshot', params);
};

export const DeleteMCPToolScreenshot = (params: any) => {
  return axiosInstance.post('/MCPTool/DeleteMCPToolScreenshot', null, { params });
};



// ...可以继续添加更多项目相关的 API 方法

export const getWriteBackPreview = (params: any) => {
  return axiosInstance.get('/TestCase/GetWriteBackPreview', { params });
};

export const writeBackStandardSteps = (params: any) => {
  return axiosInstance.post('/TestCase/WriteBackStandardSteps', params);
};

// WriteBack: undo write-back completed status
export const UndoWriteBackCompleted = (data: { testCaseId: number }) => {
  return axiosInstance.post('/TestCase/UndoWriteBackCompleted', data);
};

// WriteBack: get write-back status
export const GetWriteBackStatus = (params: { testCaseId: number }) => {
  return axiosInstance.get('/TestCase/GetWriteBackStatus', { params });
};

// WriteBack: get original steps from CaseArchive
export const GetOriginalSteps = (params: { testCaseId: number }) => {
  return axiosInstance.get('/CaseArchive/GetCaseDetailByTestCaseId', { params });
};

export const getExecutionTraceByRunGuid = (runGuid: string) => {
  return axiosInstance.get('/ExecutionTrace/GetByRunGuid', { params: { runGuid } });
};

export const getExecutionTraceByRunBatchGuid = (runBatchGuid: string) => {
  return axiosInstance.get('/ExecutionTrace/GetByRunBatchGuid', { params: { runBatchGuid } });
};

export const getExecutionTraceByTestCaseId = (testCaseId: string | number, suiteId: string | number) => {
  return axiosInstance.get('/ExecutionTrace/GetList', { params: { TestCaseId: testCaseId, SuiteId: suiteId } });
};

export const checkBatchRunDependencies = (params: { suiteId: string | number; testCaseIds: string }) => {
  return axiosInstance.get('/Suite/CheckBatchRunDependencies', { params, timeout: 5000 });
};

export const getDashboardStatistics = (projectId?: number) => {
  return axiosInstance.get('/Dashboard/GetDashboardStatistics', {
    params: projectId ? { projectId } : {},
    silent: true,
  } as any);
};

export const getPipelineRunReport = (
  projectId: string | null,
  opts?: { signal?: AbortSignal },
) => {
  return axiosInstance.get('/Dashboard/GetPipelineRunReport', {
    params: projectId ? { projectId } : {},
    silent: true,
    signal: opts?.signal,
  } as any);
};

/** Phase 4 Task 4.1: Read harness-internal artifact JSON for drill-down.
 * Calls MCP endpoint GET /api/harness-artifact/read?project=&artifact=
 * Returns { project, artifact, content, truncated, size_bytes }.
 */
export const readHarnessArtifact = (
  project: string,
  artifact: string,
  opts?: { full?: boolean },
) => {
  // Spec visualize-complex-scenario-process Task 5: `full=1` skips the MCP
  // endpoint's 50KB preview truncation (10MB ceiling) — required for the
  // ~1.2MB generated_cases_v2_resolved.json journey-modal data.
  return mcpAxiosInstance.get('/api/harness-artifact/read', {
    params: opts?.full ? { project, artifact, full: 1 } : { project, artifact },
  });
};

/** Spec: visualize-complex-scenario-process ADD 4 — approve / revoke a P71
 * narrative journey candidate from the HarnessConsole approval panel.
 * Calls MCP endpoint POST /api/harness/narrative-journey/approve
 * (same base URL as readHarnessArtifact — port 8002 alongside MCP).
 * Body: { project, candidate_id, approve }.
 * Auth: X-Harness-Token header from VITE_HARNESS_TOKEN (must match the MCP
 * server's HARNESS_TOKEN env; mismatch → HTTP 401).
 */
export const approveNarrativeJourney = (project: string, candidateId: string, approve: boolean) => {
  return mcpAxiosInstance.post(
    '/api/harness/narrative-journey/approve',
    { project, candidate_id: candidateId, approve },
    {
      headers: { 'X-Harness-Token': import.meta.env.VITE_HARNESS_TOKEN || '' },
    },
  );
};

/** Spec: integrate-llm-augmentation-into-pipeline Phase 1.
 * Fetch per-call-site LLM usage status from the singleton LlmUsageTracker.
 * Calls MCP endpoint GET /api/harness/llm-usage-status on the Python MCP
 * server (same base URL as readHarnessArtifact — port 8002 alongside MCP).
 * Returns { llm_augmented, llm_diagnose, pipeline_running, call_sites, generated_at }.
 * Frontend polls every 3s when pipeline_running=true (see useLlmUsageStatus).
 */
export const getLlmUsageStatus = () => {
  return mcpAxiosInstance.get('/api/harness/llm-usage-status');
};

/** Spec: reflect-ontology-ai-first-dimensions Task 5.1 — delta-run trigger
 * channel. Runs the thin orchestrator scripts/ops/delta_run.py (Task 4) on
 * the Python MCP server (same base URL as readHarnessArtifact — port 8002).
 * POST /api/harness/delta-run — body { project, mode, execute }.
 *   execute=false → synchronous dry-run result (estimate: affected case
 *   count / report as-of / planned commands). Completes in seconds.
 *   execute=true → background launch (canary+pool can take hours);
 *   NEVER called automatically by the UI — only on explicit user confirm.
 */
export interface DeltaRunPlannedStep {
  label: string;
  command: string;
}

export interface DeltaRunReport {
  project: string;
  mode: string;
  execute: boolean;
  running?: boolean;
  started_at?: string;
  finished_at?: string;
  affected_cases?: number;
  as_of?: string;
  planned_steps?: DeltaRunPlannedStep[];
  output_tail?: string;
  exit_code?: number;
  /** Background-launch response only: */
  started?: boolean;
  canary?: number;
  report?: string;
  note?: string;
}

export const triggerDeltaRun = (
  project: string,
  mode: 'rerun-affected' | 'regen-delta',
  execute: boolean,
) => {
  return mcpAxiosInstance.post('/api/harness/delta-run', { project, mode, execute });
};

/** Spec: reflect-ontology-ai-first-dimensions Task 5.1 — companion read for
 * the background execute launch. Returns {"running": true} while in flight,
 * the _delta_run_report.json content once written, 404 when no run yet. */
export const getDeltaRunStatus = (project: string) => {
  return mcpAxiosInstance.get('/api/harness/delta-run/status', {
    params: { project },
  });
};

export const getAiSuggestion = (testCaseId: number | string, suiteId: number | string) => {
  return axiosInstance.get('/TestCaseRunResult/GetAiSuggestion', {
    params: { testCaseId: String(testCaseId), suiteId: String(suiteId) },
    silent: true,
  } as any);
};

// Phase 4 (Plugin L6): Accept an LLM-generated diagnosis and persist it to the
// DebugInfo table with Category=12 (LLMDiagnosis) and source="llm" tag.
// Called from AiSuggestionModal when the user clicks "Accept" on an LLM diagnosis.
export interface AcceptLlmDiagnosisPayload {
  TestCaseId: number;
  SuiteId: number;
  TestCaseName?: string;
  RunGuid?: string;
  WhatFailed?: string;
  WhyItFailed?: string;
  QuickFix?: string;
  Confidence: number;
}

export const acceptLlmDiagnosis = (payload: AcceptLlmDiagnosisPayload) => {
  return axiosInstance.post('/TestCaseRunResult/AcceptLlmDiagnosis', payload, {
    silent: true,
  } as any);
};

// ============================================================================
// Harness Pipeline API — POST /api/Harness/Start, GET /api/Harness/Status/{runId}
// Phase D3: connects HarnessConsole.tsx handleStart to the Python semantic
// harness pipeline subprocess (HarnessBLL).
// ============================================================================

export interface HarnessStartParams {
  project: string;
  mode: string;
  source_code_path?: string;
  app_url?: string;
  login_username?: string;
  login_password?: string;
  db_library_project_id?: string;
  from_stage?: string;
  skip_runtime_probe?: boolean;
  skip_precheck?: boolean;
  skip_self_verify?: boolean;
  /** Spec: harness-ai-augmentation-research Task X.4.
   * When true, the backend appends `--llm-augmented` to the subprocess args,
   * enabling L1/L2/L3 AI plugins at stages 1, 3, 5. Off by default
   * (spec §4 Principle 4 — opt-in, not default). */
  llm_augmented?: boolean;
  /** Theme 5: When true, the backend appends `--auto-execute` to the
   * subprocess args. After import_postprocess, the pipeline enqueues all
   * imported cases via TestCaseEnqueueService (RunResult=NotRun →
   * RunStatus=NoStart). Default false — cases stay NotRun and the Harness
   * Console shows a post-completion CTA banner. */
  auto_execute?: boolean;
  // PascalCase aliases — HarnessConsole sends these so ASP.NET Core binds
  // to HarnessStartParams C# properties (snake_case does not bind).
  SourceCodePath?: string;
  AppUrl?: string;
  LoginUsername?: string;
  LoginPassword?: string;
  DbLibraryProjectId?: string;
  FromStage?: string;
  SkipRuntimeProbe?: boolean;
  SkipPrecheck?: boolean;
  SkipSelfVerify?: boolean;
  LlmAugmented?: boolean;
  AutoExecute?: boolean;
}

/** Spec: harness-ai-augmentation-research Task X.2.
 * Status of a single AI plugin (L1-L7) attached to a pipeline stage.
 * The backend does NOT yet emit these fields — the frontend gracefully
 * hides the AI Plugin Output section when `ai_plugins` is missing. */
export interface AIPluginStatus {
  /** Plugin identifier: "L1" | "L2" | "L3" | "L4" | "L5" | "L6" | "L7". */
  plugin_id: string;
  /** Human-readable plugin name (e.g., "doc_rule_extractor"). */
  plugin_name: string;
  /** Pipeline stage this plugin is attached to (1-7). */
  stage: number;
  status: 'running' | 'succeeded' | 'failed' | 'fallback' | 'skipped';
  /** Number of artifacts produced by this plugin (rules / triples / cases). */
  artifact_count: number;
  /** Estimated cost in USD for this plugin's LLM calls. */
  cost_usd: number;
  /** Populated when status is "failed" — short error message. */
  error_message?: string;
}

/** Spec: harness-ai-augmentation-research Task X.3.
 * Aggregated cost summary for an entire AI-augmented pipeline run.
 * Emitted by the pipeline subprocess when `--llm-augmented` is on. */
export interface AICostSummary {
  total_cost_usd: number;
  total_llm_calls: number;
  per_plugin: Array<{
    plugin_id: string;
    plugin_name: string;
    cost_usd: number;
    call_count: number;
  }>;
  /** True when total_cost_usd > $5 (spec §4 Principle 5 — cost guard). */
  threshold_exceeded: boolean;
}

// NOTE: backend uses DefaultContractResolver (PascalCase). Field names must
// match the C# DTO property names exactly (RunId, Status, CurrentStage, ...).
export interface HarnessLogLine {
  Ts: string;
  Stream: string; // stdout | stderr | stage | error
  Text: string;
}

export interface HarnessStatusResult {
  RunId: string;
  Project?: string;
  Mode?: string;
  Status: string; // running | success | failed | cancelled | not_found
  StartedAt?: string;
  FinishedAt?: string;
  ExitCode?: number;
  Error?: string;
  CurrentStage?: string;
  Logs: HarnessLogLine[];
  NextFromIndex: number;
  TotalLogLines: number;
  /** Spec: harness-ai-augmentation-research Task X.2.
   * Populated when `--llm-augmented` is on. Each entry describes one AI
   * plugin's status (running/succeeded/failed/fallback). The frontend
   * shows an "AI Enhanced" badge on stage cards and an "AI Plugin Output"
   * section in the stage detail panel. Missing when the backend does not
   * yet emit AI plugin status (rule-based only run). */
  ai_plugins?: AIPluginStatus[];
  /** Spec: harness-ai-augmentation-research Task X.3.
   * Populated when the pipeline finishes with `--llm-augmented` on.
   * Aggregated cost summary across all AI plugins. */
  ai_cost_summary?: AICostSummary;
}

/** Start a new harness pipeline run. Returns { runId, status } (anonymous
 * object — serialized with the exact casing used in the controller). */
export const startHarnessPipeline = (params: HarnessStartParams) => {
  return axiosInstance.post('/api/Harness/Start', params);
};

/** Theme 5: Enqueue all imported (NotRun) test cases for a project.
 * Called by the PipelineCompletionBanner "Execute all imported cases"
 * button. Transitions cases from RunResult=NotRun → RunStatus=NoStart
 * (eligible for AutoJob pickup). Returns BatchEnqueueResult with
 * TotalEnqueued / TotalFailed. */
export const enqueueAllForProject = (params: {
  ProjectId: string;
  EnvironmentId: string;
  SuiteId?: string;
  TestCaseIds?: string[];
}) => {
  return axiosInstance.post('/TestCase/EnqueueAllForProject', params);
};

/** Poll status + new log lines for a pipeline run.
 * Pass fromIndex to fetch only logs added after that index (incremental polling). */
export const getHarnessStatus = (runId: string, fromIndex = 0) => {
  return axiosInstance.get<HarnessStatusResult>(`/api/Harness/Status/${runId}`, {
    params: { fromIndex },
    silent: true,
  } as any);
};

/** Cancel a running pipeline (kill subprocess). */
export const cancelHarnessPipeline = (runId: string) => {
  return axiosInstance.post(`/api/Harness/Cancel/${runId}`);
};

/** spec: harness-business-content-persist-to-db Task 10
 * List recent harness pipeline runs from the backend DB (HarnessRunEntity).
 * The list is cross-machine visible — rows started on machine A are visible
 * to machine B. Rows with status="running" that are not the current live runId
 * are marked as "abandoned" by the frontend (stale — process restart left
 * them in "running" state). */
export const listRecentHarnessRuns = (limit = 10) => {
  return axiosInstance.get<HarnessStatusResult[]>(`/api/Harness/Recent`, {
    params: { limit },
  });
};

// ── spec: harness-console-ux-fixes Task 1+2 — Step 2 inputs persistence ──

export interface HarnessInputs {
  // CRITICAL: ProjectId must be string, not number. Values like
  // 1001196378115809280 exceed Number.MAX_SAFE_INTEGER (2^53-1). Using
  // `number` causes parseInt to lose precision (→ 1001196378115809300),
  // which then fails to match DB rows. The backend's StringJsonConverter
  // already treats ProjectId as string over the wire — we just need to
  // stop parsing it to a JS number on the frontend.
  ProjectId?: string;
  SourceCodePath?: string;
  ApplicationUrl?: string;
  LoginUsername?: string;
  LoginPassword?: string;
  Mode?: string;
  SkipRuntimeProbe?: boolean;
  SkipPrecheck?: boolean;
  SkipSelfVerify?: boolean;
}

/** Load saved Step 2 form inputs from DB by projectId.
 * Spec: harness-console-ux-fixes Task 2.2 — called on project selection change.
 * Returns null if no saved inputs exist for this project.
 * NOTE: projectId is string (not number) to avoid JS Number precision loss
 * for values > 2^53-1 (e.g. 1001196378115809280). */
export const loadHarnessInputs = (projectId: string) => {
  return axiosInstance.get<HarnessInputs | null>(`/api/Harness/LoadInputs`, {
    params: { projectId },
  });
};

/** Save Step 2 form inputs to DB (EF Core Upsert by ProjectId).
 * Spec: harness-console-ux-fixes Task 2.3 — debounced 800ms on input change.
 * Non-blocking: caller handles failure (shows "save failed" indicator). */
export const saveHarnessInputs = (inputs: HarnessInputs) => {
  return axiosInstance.post(`/api/Harness/SaveInputs`, inputs);
};

/** Clean intermediate JSON artifacts for a project (clean restart).
 * Spec: harness-console-ux-fixes Task 9+10 — called before starting fresh.
 * Returns { cleared: string[], skipped: string[] }. */
export const cleanHarnessArtifacts = (projectSlug: string) => {
  return axiosInstance.post(`/api/Harness/CleanProjectArtifacts/${projectSlug}`);
};

// ============================================================================
// AI Augmentation APIs (spec §0.6 — Auto-merge + Quarantine coexistence)
// ============================================================================

/** Spec §0.6.2 / Task X.5: Revert AI artifacts (top-level `source: "llm"`
 * entries) from the per-run output files of the specified run's project.
 *
 * Revert boundary (explicit):
 * - Reverted: top-level array elements with `source: "llm"` in per-run files
 * - NOT reverted: downstream per-run files (L3 cases built from L1 rules persist)
 * - NOT reverted: data imported to external systems (DB rows unchanged)
 *
 * Returns: { runId, reverted: {filename: count}, totalDeleted: N } */
export const revertHarnessArtifacts = (runId: string) => {
  return axiosInstance.post(`/api/Harness/RevertArtifacts/${runId}`);
};

/** Spec §0.6.2: Count LLM artifacts per per-run file. Used to populate the
 * "AI Enhanced" badge tooltip with per-plugin breakdown. */
export const countHarnessArtifacts = (runId: string) => {
  return axiosInstance.get<{ runId: string; counts: Record<string, number>; total: number }>(
    `/api/Harness/CountArtifacts/${runId}`
  );
};

/** Spec §0.6.3 / Task X.6: List L7 quarantine suggestions for a project.
 * Returns parsed JSON array of suggestion objects. */
export const listQuarantineSuggestions = (project: string) => {
  return axiosInstance.get<any[]>(`/api/Harness/QuarantineList`, {
    params: { project },
  });
};

/** Spec §0.6.3: Approve a quarantine suggestion. Sets status="approved",
 * validated_count=0 (counter increments on next 3 successful pipeline runs).
 * Auto-promote fires at next StartPipeline entry when validated_count >= 3. */
export const approveQuarantineSuggestion = (
  project: string,
  suggestionId: string,
  reviewer = '',
  comment = ''
) => {
  return axiosInstance.post(`/api/Harness/QuarantineApprove`, null, {
    params: { project, suggestionId, reviewer, comment },
  });
};

/** Spec §0.6.3: Reject a quarantine suggestion. Sets status="rejected" and
 * resets validated_count to 0 (so it can't accidentally promote). */
export const rejectQuarantineSuggestion = (
  project: string,
  suggestionId: string,
  reviewer = '',
  comment = ''
) => {
  return axiosInstance.post(`/api/Harness/QuarantineReject`, null, {
    params: { project, suggestionId, reviewer, comment },
  });
};

/** Spec §0.6.6 / Task X.9: List archived per-run file versions (5 most
 * recent per file). Used by the "View History" dropdown in stage cards. */
export const listArtifactHistory = (project: string) => {
  return axiosInstance.get<Record<string, Array<{
    source: string;
    timestamp: string;
    path: string;
    size_bytes: number;
  }>>>(`/api/Harness/ArtifactHistory`, {
    params: { project },
  });
};

/** Spec §0.6.6: Read a specific archived JSON file. Used by the "View Diff"
 * modal to compare current vs an archived version. */
export const readArtifactArchive = (project: string, filename: string) => {
  return axiosInstance.get<string>(`/api/Harness/ArtifactArchive`, {
    params: { project, filename },
  });
};

export const getVariableDependencyGraph = (suiteId: string) => {
  return axiosInstance.get('/Suite/GetVariableDependencyGraph', { params: { suiteId } });
};

// ============================================================================
// Interactive Case Recorder API (v3.0 — Phase 3: Task 8)
// Spec: interactive-case-recorder/spec.md §3.1 / §4
// 后端路由 [Route("api/recording")]，所以前端调用需带 /api 前缀。
// 请求体 camelCase（CamelCaseToPascalCaseMiddleware 自动转 PascalCase），
// 响应体 PascalCase（与现有接口一致）。
// ============================================================================

/** POST /api/recording/start — 前端点"开始录制"，进入 RecordingInProgress */
export const startRecording = (runGuid: string) => {
  return axiosInstance.post('/api/recording/start', { runGuid });
};

/** POST /api/recording/stop — 前端点"完成录制"，唤醒 Orchestrator 继续执行 */
export const stopRecording = (runGuid: string, steps?: any[]) => {
  return axiosInstance.post('/api/recording/stop', { runGuid, steps });
};

/** POST /api/recording/pause — v3.0 新增：前端点"暂停"，设置 _pauseRequested 信号 */
export const pauseRecording = (runGuid: string) => {
  return axiosInstance.post('/api/recording/pause', { runGuid });
};

/** GET /api/recording/status/{runGuid} — 前端 60s 轮询查询录制状态 */
export const getRecordingStatus = (runGuid: string) => {
  return axiosInstance.get(`/api/recording/status/${runGuid}`);
};

/** GET /api/recording/steps/{runGuid} — 录制完成后拉取 TestStepItem[] */
export const getRecordedSteps = (runGuid: string) => {
  return axiosInstance.get(`/api/recording/steps/${runGuid}`);
};

// ============================================================================
// Ghost Intent Hint API (ghost-intent-hint-and-smart-tips Phase 3)
// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Ghost Hint API Endpoint"
// GET /api/smarthint/ghost — surfaces the failed step's IntentHint when a
// step has failed in 3+ recent finished runs. Response uses PascalCase
// (backend DefaultContractResolver preserves property casing).
// ============================================================================

/** Ghost hint payload returned by GET /api/smarthint/ghost. */
export interface GhostHint {
  ShowGhost: boolean;
  FailedStepNo: number | null;
  IntentHint: string;
  ActionSummary: string;
  HumanMessage: string;
  ConsecutiveStepFailures: number;
}

/** GET /api/smarthint/ghost?testCaseId={id}&environmentId={id} */
export const fetchGhostHint = (testCaseId: string | number, environmentId: string | number) => {
  return axiosInstance.get('/api/smarthint/ghost', {
    params: { testCaseId, environmentId },
    silent: true,
  } as any);
};

// ============================================================================
// Daily Smart Tips API (ghost-intent-hint-and-smart-tips Phase 4)
// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Daily Tips API Endpoint"
// GET /api/smarthint/daily — returns cached/static tips for the RunMonitor
// empty state. Query is silent (no error toast) and cached for 1 hour.
// ============================================================================

/** Single tip item returned by the daily tips endpoint. */
export interface SmartTipItem {
  title: string;
  content: string;
  category: 'writing' | 'debugging' | 'variables' | 'recording' | 'locator';
  source?: 'docs' | 'telemetry' | 'both';
}

/** Response shape of GET /api/smarthint/daily. */
export interface DailyTipsResult {
  source: 'cache' | 'static';
  tips: SmartTipItem[];
  generatedAt: string | null;
}

/** GET /api/smarthint/daily — fetch daily smart tips for the RunMonitor empty state. */
export const fetchDailyTips = async (): Promise<DailyTipsResult> => {
  const res = await axiosInstance.get('/api/smarthint/daily', {
    silent: true,
  } as any);
  const data = res.data?.Data ?? res.data;
  // Defensive: backend may return null/undefined when no tips are cached yet.
  if (!data) {
    return { source: 'static', tips: [], generatedAt: null };
  }
  return data as DailyTipsResult;
};

// ============================================================================
// P1-Task9/10 (harness-runtime-executability-precheck): closed-loop re-run API.
// Spec: harness-runtime-executability-precheck/spec.md, requirement #5.
// GET /TestCase/GetPrecheckFailedCount — used by the frontend to decide whether
//   to show the "Re-run precheck" button (button only visible when N > 0).
// POST /TestCase/RerunPrecheckFailed — re-runs the runtime executability
//   precheck against all cases with PrecheckResult = "failed" (optionally
//   "not_run") for the given project. Does NOT require a full batch run.
// ============================================================================

/** Per-case precheck result returned by the re-run endpoint. */
export interface RerunPrecheckCaseResult {
  TestCaseId: number;
  TestName: string;
  /** Current precheck_result: "passed" | "failed" | "skipped". */
  PrecheckResult: string;
  PrecheckFailedStep: number | null;
  PrecheckFailedReason: string | null;
  /** Previous PrecheckResult before this re-run (for flip detection). */
  PreviousResult: string | null;
  /** True when the case was auto-unblocked (Blocked → NoStart). */
  WasUnblocked: boolean;
}

/** Response payload for POST /TestCase/RerunPrecheckFailed. */
export interface RerunPrecheckResponse {
  Total: number;
  Passed: number;
  Failed: number;
  Skipped: number;
  Unblocked: number;
  Results: RerunPrecheckCaseResult[];
  ErrorMessage: string | null;
}

/** Request body for POST /TestCase/RerunPrecheckFailed.
 * NOTE: ProjectId is string (not number) to avoid JS Number precision loss
 * for values > 2^53-1 (e.g. 1001196378115809280). Backend long binds from string. */
export interface RerunPrecheckRequest {
  ProjectId: string | number;
  /** Run the precheck browser in headed mode for debugging. Default false. */
  Headed?: boolean;
  /** When true, also re-check cases with PrecheckResult = "not_run". Default false. */
  IncludeNotRun?: boolean;
}

/**
 * GET /TestCase/GetPrecheckFailedCount?projectId=N — fetch the count of cases
 * with PrecheckResult = "failed" for the given project. Used by the frontend
 * to decide whether to show the "Re-run precheck" button (only when N > 0).
 *
 * The request is silent (no error toast) so the page doesn't show errors when
 * the project has no precheck data yet (legacy projects).
 */
export const getPrecheckFailedCount = async (projectId: string | number): Promise<number> => {
  const res = await axiosInstance.get('/TestCase/GetPrecheckFailedCount', {
    params: { projectId },
    silent: true,
  } as any);
  // Backend wraps the count in { Tag: 1, Data: { Count: N } }.
  const data = res.data?.Data ?? res.data;
  return data?.Count ?? 0;
};

/**
 * POST /TestCase/RerunPrecheckFailed — re-run the runtime executability
 * precheck against all failed (optionally not_run) cases in the project.
 * This is a long-running operation (1-5 minutes depending on case count),
 * so callers should disable the button and show a progress indicator.
 *
 * On success, returns the summary + per-case results. The BLL auto-unblocks
 * cases that flipped failed → passed (RunStatus Blocked → NoStart).
 */
export const rerunPrecheckFailed = async (
  request: RerunPrecheckRequest
): Promise<RerunPrecheckResponse> => {
  const res = await axiosInstance.post('/TestCase/RerunPrecheckFailed', request);
  // Backend wraps the result in { Tag: 1, Data: <RerunPrecheckResponse> }.
  const data = res.data?.Data ?? res.data;
  return data as RerunPrecheckResponse;
};

// ============================================================================
// CapabilityGap API — Action Items Card (HarnessConsole/ActionItemsCard.tsx)
// Endpoints under /api/capabilitygap/* (lowercase, separate from /api/Harness).
// Surfaces open pipeline TODOs grouped by GapType so the user can fix them
// in Trae/Cursor and then click "Mark as Done" to close them.
// ============================================================================

/** CapabilityGap entity (matches backend CapabilityGapEntity).
 * SuggestedFix is nullable on the backend — present when the rule engine
 * has a fix recommendation (used by ActionItemsCard yellow Alert). */
export interface CapabilityGapItem {
  Id: number;
  Project: string;
  Context: string;        // "page" | "case" | "coverage" | "ontology" | "dry_run"
  Action: string;         // e.g., "click", "verify", "AccountPage"
  TargetType: string;     // "button" | "table" | "page" | "case"
  OccurrenceCount: number;
  Status: string;         // "open" | "resolved"
  GapType: number;        // 1=NoBuilder, 2=BuilderFailure, 3=RecordingDiscovered,
                          // 4=CoverageGap, 5=FailureClassification, 6=OntologyGap,
                          // 7=DryRunFailure
  ErrorPattern: string;
  RootCauseCode: string;
  SuggestedFix?: string | null;
  FirstSeen: string;
  LastSeen: string;
  /** P8-DiagRich: diagnostic snapshot fields for AI prompt generation */
  FailedScript?: string;
  PageUrl?: string;
  DomSummary?: string;
  RunGuid?: string;
  IntentSnippet?: string;
  StepNo?: number;
  RootStepNo?: number;
  IsCascadedFailure?: boolean;
  /** P-ResolvedTracking: who resolved — "auto" / "manual" / "ai" */
  ResolvedBy?: string;
  /** P-ResolvedTracking: when resolved */
  ResolvedAt?: string;
  /** P-ResolvedTracking: which run resolved it */
  ResolvedRunGuid?: string;
}

/** Request body for POST /api/capabilitygap/resolve-batch.
 * All fields optional — backend matches whichever fields are non-null. */
export interface CapabilityGapBatchResolveParams {
  Project?: string;
  Context?: string;
  Action?: string;
  ErrorPattern?: string;
  GapType?: number;
}

/** GET /api/capabilitygap/list?project=&status= — fetch open gaps for a project.
 * Returns the standard { Tag, Data } envelope; callers read res.data.Data. */
export const listCapabilityGaps = (project: string, status = 'open') => {
  return axiosInstance.get('/api/capabilitygap/list', {
    params: { project, status },
  });
};

/**
 * GET /api/capabilitygap/resolved-in-run
 * P-ResolvedTracking: 获取本次 run resolve 的所有 gap。
 */
export const listResolvedInRun = (project: string, runGuid: string) => {
  return axiosInstance.get('/api/capabilitygap/resolved-in-run', {
    params: { project, runGuid },
  });
};

/**
 * GET /api/capabilitygap/all-resolved
 * P-ResolvedTracking: 获取项目所有 resolved 的 gap（不限制 runGuid）。
 */
export const listAllResolved = (project: string) => {
  return axiosInstance.get('/api/capabilitygap/all-resolved', {
    params: { project },
  });
};

/**
 * POST /api/capabilitygap/resolve — mark a single gap as resolved by Id.
 * P-ResolvedTracking: resolvedBy = "manual" (用户点按钮) / "ai" (AI 工具)
 */
export const resolveCapabilityGap = (id: number, resolvedBy: string = 'manual') => {
  return axiosInstance.post('/api/capabilitygap/resolve', { Id: id, ResolvedBy: resolvedBy });
};

/** POST /api/capabilitygap/resolve-batch — batch-resolve all matching open gaps.
 * Matches by Project+Context+Action+ErrorPattern+GapType (any subset).
 * P-ResolvedTracking: resolvedBy = "manual" / "ai" */
export const resolveCapabilityGapBatch = (params: CapabilityGapBatchResolveParams) => {
  return axiosInstance.post('/api/capabilitygap/resolve-batch', params);
};
