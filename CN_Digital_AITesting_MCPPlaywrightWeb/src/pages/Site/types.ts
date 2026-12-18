// import type { Key } from 'react';
import type { TableRowSelection } from 'antd/es/table/interface';
import { getProjectIdFromUrlOrStorage } from '@/utils/routeContext';

export type RowSelection<T> = TableRowSelection<T>;

export interface TestCase {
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
    RunHistoryId: string;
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
    Knowledge?: string;
}

export interface DrawerFormValues {
    id: string;
    name: string;
    description: string;
    role: string;
    queueSize: string;
    projectId: string;
    isBVT?: boolean;
    testPhase?: string;
    /**
     * Suite 级 LoginMutex 开关（Spec P5 灰度发布）。
     * undefined=跟随全局配置，true=强制启用，false=强制禁用。
     */
    enableLoginMutex?: boolean | null;
}

export interface Associate {
    Id: number | string;
    Name: string;
}

export interface SuiteItem {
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
    NoStartCount: number;
    NoRunCount: number;
    CancelledCount: number;
    BaseCreateTime: string;
    QueueSize: string;
    Maxmum: number;
    Description: string;
    RunTime?: string;
    IsBVT?: boolean;
    TestPhase?: string;
    /**
     * Suite 级 LoginMutex 开关（Spec P5 灰度发布）。
     * null=跟随全局配置，true=强制启用，false=强制禁用。
     */
    EnableLoginMutex?: boolean | null;
}

export interface StatsInfo {
    Id: string;
    Count: number;
    Pass: number;
    Fail: number;
    Pending: number;
    Running: number;
    NoStartCount: number;
    NoRunCount: number;
    CancelledCount: number;
    BaseModifyTime: string;
    Description: string;
    RunTime?: string;
}

export interface StatusCase {
    TestSteps: string;
    ExpectResult: string;
    ActualResult: string;
    TestCase?: any;
    Url?: string;
    Id?: string;
}

export interface QueueItem {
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
    SuiteName?: string;
    EnvironmentName: string;
    EnvironmentId: string;
}

export interface RunningQueueItem {
    key: string;
    testCaseId: string;
    suite: string;
    testCaseName: string;
    module: string;
    status: string;
    StartRunTime: string;
    EndRunTime: string;
    runLogId?: string;
    batchRunId?: string;
    Id: string;
    EnvironmentId: string;
    EnvironmentName: string;
}

export interface SearchFilters {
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
    isAutomation?: string;
}

export interface PaginationState {
    current: number;
    pageSize: number;
    total: number;
}

export type FieldConfig = {
    name: string;
    label: string;
    type: 'text' | 'select' | 'selectMultiple';
    placeholder: string;
    rules: { required: boolean; message: string }[];
    options?: any[];
};

export const DEFAULT_SEARCH_FILTERS: SearchFilters = {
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
};

export interface VariableInfo {
    UserVarName: string;
    ResolvedValue: string;
    SourceTestCaseId: string;
}

export interface TestCaseDependencyInfo {
    TestCaseId: string;
    TestCaseName: string;
    OutVariables: VariableInfo[];
    InVariables: VariableInfo[];
    DependsOn: string[];
    ConsumedBy: string[];
}

export interface VariableDependencyGraph {
    TestCases: TestCaseDependencyInfo[];
}

export const SELECTED_VERSION = 'V1.0.1';

export const getSelectedProject = () => {
    return getProjectIdFromUrlOrStorage(window.location.search) || 0;
};
