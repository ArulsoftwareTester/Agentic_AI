export type DebugInfoEntry = {
  Id: number;
  Timestamp: string;
  TestCaseId: string | null;
  TestCaseName: string | null;
  StepNo: number | null;
  Category: 'Variable' | 'Dependency' | 'Execution' | 'Validation' | 'System';
  Severity: number; // 0=Info, 1=Warn, 2=Error
  Message: string;
  Detail: string | null;
  ExpectedValue: string | null;
  ActualValue: string | null;
  ProviderTestCaseName: string | null;
  ProviderStepNo: number | null;
  Suggestion: string | null;
  StackTrace: string | null;
  RunGuid?: string | null;
};

export type DebugInfoErrorItem = {
  StepNo: number;
  Category: string;
  Severity: string;
  Message: string;
  Detail: string | null;
  Suggestion: string | null;
  ExpectedValue: string | null;
  ActualValue: string | null;
  ExecutionSource: string | null;
  Phase: string | null;
};

export type AiAnalysisResult = {
  IssueSummary: string | null;
  AiSuggestion: string | null;
  WhatFailed: string | null;
  WhyItFailed: string | null;
  QuickFix: string | null;
  CopyForAiText: string | null;
  Errors: DebugInfoErrorItem[] | null;
};

export type Response<T> = {
  Tag: number;
  Message: string;
  Description: string;
  MessageCode: string | null;
  DebugInfo: DebugInfoEntry[] | null;
  Total: number;
  Data: T;
};
