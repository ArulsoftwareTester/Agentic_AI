export type SuiteItem = {
  Name: string;
  Role: string;
  BaseCreateTime: string;
  BaseModifyTime: string;
  Count: number;
  Pass: number;
  Fail: number;
  Pending: number;
  Running?: number;
  Id: number;
  DebugMode?: number;
  DebugInfoLevel?: number;
}

export type suiteDetail = {
    TestPhase?: string;
    Id: string;
    SuiteId?: string;
    TestName?: string;
    ProjectId?: string;
    AccountId?: string;
    LibraryId?: string;
    FileUploadId?: string;
    TestId?: string;
    TestCaseDetail?: string;
    Module?: string;
    Priority?: number;
    Role?: string;
    Status?: string;
    Preconditions?: string;
    ExpectedResult?: string;
    Tag?: string;
    Type?: string;
    BreakingId?: string;
    Requestresolution?: string;
    IsAutomation?: boolean;
    ActualResult?: null;
    Teststeps?:null;
    RunResult?: number;
    RunStatus?: number;
    EndRunTime?: string;
    RunGuid?: string | null;
    PostResult?: null;
    IsLockQuery?: boolean;
    AutoStepLock?: boolean;
    BaseVersion?: number;
    BaseModifyTime?: string;
    BaseModifierId?: number;
    BaseCreateTime?: string;
    AssociateTestSuite?:string;
    ScreenName?: number;
    CaseArchiveId?: string;
    /** 路由平台（GetTestcase 透出，app-ux-journey §4.4/P1-1）：0=Web/1=Android/2=iOS；
     *  注意与创建表单 0-4 的 platform 语义不同，提交时须映射（见 useRunMonitor.toInputPlatform） */
    PlatformInt?: number;
    SuiteId?: string;
    Tag?: string;
    Type?: string;
    BreakingId?: string;
    Requestresolution?: string;
    IsAutomation?: boolean;
};


export type Step = {
    step_no: Number,
    action: string,
    expectation: string
};
export type TestResult = {
    Started?: boolean;
    Steps: Array<Step>,
    TestStepsOptimized?: boolean;
    ScriptGenerated?: boolean;
    VideoSaved?: boolean;
    Finished?: boolean;
    StepsDetail?: TestStep[];
    ScreenShortList?: string[];
    VideoUrl?: string;
    RunGuid?: string | null;
    RunBatchGuid?: string | null;
    FailurePhase?: string;
    FailureMessage?: string;
    FailureSuggestion?: string;
    ExecutionTraces?: ExecutionTraceItem[];
}

export type ExecutionTraceItem = {
    Id?: number | string;
    Phase: string;
    Status: string;
    StartTime?: string | null;
    EndTime?: string | null;
    OutputSnapshot?: string | null;
    DurationMs?: number | null;
    ErrorMessage?: string | null;
    Suggestion?: string | null;
}

export type TestStep = {
    /** P-Fix-StepOffset: original step number (1-based) from the test case definition.
     *  Allows frontend to match StepsDetail entries with displaySteps by step_no,
     *  regardless of auxiliary-step filtering. */
    StepNo?: number;
    TestSteps: string;
    ExpectResult: string;
    ActualResult: string;
    IsSuccess: boolean;
    McpTool?: string;
    IsMcpUpdated?: boolean;
    /** backend: IsMCPTool */
    IsMCPTool?: boolean;
    /** backend: MCPToolId */
    MCPToolId?: string | number;
    /** compat: older camelCase */
    isMCPTool?: boolean;
    /** compat: older camelCase */
    mcpToolId?: string | number;
    /** backend JSON: ScreenShortUrls (PascalCase, DefaultContractResolver) */
    ScreenShortUrls?: string[];
    /** compat: older camelCase */
    screenShortUrls?: string[];
}

export type StepLockInfo = {
    StepNo: number;
    TestSteps: string;
    TestScript: string;
}

export type StepLockStatusResult = {
    AutoStepLock: boolean;
    IsLockQuery: boolean;
    LockedStepCount: number;
    TotalStepCount: number;
    LockedSteps: StepLockInfo[];
}

export type WriteBackVariableMapping = {
    UserVarName: string;
    OriginalValue: string;
    ResolvedValue: string;
    ContractType: number;
    IsPreserved: boolean;
}

export type WriteBackChangeSummary = {
    SourceStepCount: number;
    TargetStepCount: number;
    ActionChangedCount: number;
    ExpectationChangedCount: number;
    VariablesPreservedCount: number;
    DeterministicValuesRestoredCount: number;
}

export type WriteBackPreviewModel = {
    TestCaseId: number;
    TestName: string;
    SourceSteps: any[];
    TargetSteps: any[];
    SourceTestCaseDetail: string;
    TargetTestCaseDetail: string;
    SourceExpectedResult: string;
    TargetExpectedResult: string;
    VariableMappings: WriteBackVariableMapping[];
    HasDifferences: boolean;
    ChangeSummary: WriteBackChangeSummary;
}

export type ExecutionPlanVariableInfo = {
  VariableName: string;
  Value: string;
  OriginalValue: string;
  ResolvedValue: string;
  Source: number;
  TestCaseId: string;
  TestCaseName: string;
  VariableState: string;
};

export type ExecutionPlanTestCaseInfo = {
  TestId: string;
  TestCaseId: string;
  TestCaseName: string;
  StepCount?: number;
  Dependencies: ExecutionPlanDependencyItem[];
};

export type ExecutionPlanDependencyItem = {
  TestCaseId: string;
  TestCaseName: string;
  TestId?: string;
  VariableName?: string;
};

export type ExecutionPlan = {
  ExecutionOrder: ExecutionPlanTestCaseInfo[];
  OutVariables: ExecutionPlanVariableInfo[];
  InVariables: ExecutionPlanVariableInfo[];
  HasDependencyErrors?: boolean;
  DependencyErrorMessages?: string[];
  ExpandedCaseIds?: string[];
};

export type VariableTraceEndpoint = {
  TestCaseId: number;
  TestCaseName: string;
  StepNo: number;
  McpParamName: string;
};

export type VariableTraceInfo = {
  VariableName: string;
  Producer: VariableTraceEndpoint | null;
  Consumers: VariableTraceEndpoint[];
};

export type PreprocessVariableItem = {
  UserVarName: string;
  OriginalValue: string;
  ResolvedValue: string;
  Order: number;
};

export type PreprocessCascadeItem = {
  TestCaseId: string;
  TestCaseName: string;
  ProvidedVariables: string[];
};

export type PreprocessInfo = {
  HasVariables: boolean;
  OutVariables: PreprocessVariableItem[];
  InVariables: PreprocessVariableItem[];
  CascadeCases: PreprocessCascadeItem[];
};

export type RunResultVO = {
  RunHistoryId: string;
  RunGuid: string;
  RunBatchGuid: string;
  PreprocessInfo: PreprocessInfo | null;
};
