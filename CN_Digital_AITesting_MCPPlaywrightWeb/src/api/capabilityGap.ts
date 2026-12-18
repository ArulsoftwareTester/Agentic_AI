import axiosInstance from './axiosInstance';

/** 能力缺口记录 */
export interface CapabilityGapEntity {
  Id?: number;
  Project?: string;
  Context?: string;
  Action?: string;
  TargetType?: string;
  RunGuid?: string;
  IntentSnippet?: string;
  OccurrenceCount?: number;
  FirstSeen?: string;
  LastSeen?: string;
  Status?: string;
  /** P3-BuilderFailure 字段 */
  GapType?: number;
  ErrorPattern?: string;
  RootCauseCode?: string;
  /** P8-DiagRich: 诊断快照字段 — 直接看脚本哪里错 + 在哪个页面 + 页面上有什么 */
  FailedScript?: string;
  PageUrl?: string;
  DomSummary?: string;
}

/** 获取缺口列表（可按 Project / Status 过滤） */
export const getCapabilityGapList = async (project?: string, status?: string) => {
  const { data } = await axiosInstance.get('api/capabilitygap/list', {
    params: { project, status },
  });
  return data;
};

/** 获取聚合摘要（按出现次数排序，只返回 open） */
export const getCapabilityGapSummary = async (project?: string) => {
  const { data } = await axiosInstance.get('api/capabilitygap/summary', {
    params: { project },
  });
  return data;
};

/** 标记为已解决 */
export const resolveCapabilityGap = async (id: number) => {
  const { data } = await axiosInstance.post('api/capabilitygap/resolve', { Id: id });
  return data;
};

/** 批量标记已解决请求体 */
export interface BatchResolveRequest {
  Project?: string;
  Context?: string;
  Action?: string;
  ErrorPattern?: string;
  /** 缺口类型：0=不限, 1=NoBuilder, 2=BuilderFailure */
  GapType?: number;
}

/** P1a: 批量标记为已解决（按 project/context/action/errorPattern/gapType 匹配 open 记录） */
export const resolveBatchCapabilityGaps = async (req: BatchResolveRequest) => {
  const { data } = await axiosInstance.post('api/capabilitygap/resolve-batch', req);
  return data;
};

/** 重新打开 */
export const reopenCapabilityGap = async (id: number) => {
  const { data } = await axiosInstance.post('api/capabilitygap/reopen', { Id: id });
  return data;
};

/** MCP 实时内存缺口（调试用） */
export const getMcpCapabilityGaps = async () => {
  const { data } = await axiosInstance.get('http://localhost:8002/api/capability_gaps', {
    skipTagValidation: true,
  } as any);
  return data;
};

/** 重置 MCP 内存缺口记录 */
export const resetMcpCapabilityGaps = async () => {
  const { data } = await axiosInstance.post('http://localhost:8002/api/capability_gaps/reset', {}, {
    skipTagValidation: true,
  } as any);
  return data;
};
