import axiosInstance from './axiosInstance';

/**
 * 能力沉淀记录（CapabilityLearnedEntity）—— "系统学会了什么"。
 * 与 CapabilityGap 表对应：Learned = 已解决的能力，Gap = 待解决的缺口。
 * Spec: stepwise-sedimentation/spec.md §3.1
 */
export interface CapabilityLearnedEntity {
  Id?: number;
  Project?: string;
  Context?: string;
  Action?: string;
  TargetType?: string;
  Selector?: string;
  SelectorHash?: string;
  /** IntentHint JSON（含 semantic_locator） */
  IntentHintJson?: string;
  /** 元素特征 JSON（tag/id/class/text/aria-label） */
  ElementFeatures?: string;
  /** Template 片段建议（P1，可选） */
  TemplateSnippet?: string;
  /** 置信度：0.7→1.0（执行成功），<0.3 标记 stale */
  Confidence?: number;
  /** 来源：recording / probe / manual / execution */
  Source?: string;
  HitCount?: number;
  OccurrenceCount?: number;
  LastUsedAt?: string;
  /** 状态：active / stale */
  Status?: string;
}

/** fast-path 查询参数 */
export interface CapabilityLearnedQueryParams {
  project?: string;
  context?: string;
  action?: string;
  targetType?: string;
  selectorHash?: string;
  topN?: number;
}

/** 获取能力列表（可按 Project / Status 过滤） */
export const getCapabilityLearnedList = async (project?: string, status?: string) => {
  const { data } = await axiosInstance.get('api/capabilitylearned/list', {
    params: { project, status },
  });
  return data;
};

/** fast-path 查询（按 Project+Context+Action 查 active 能力） */
export const queryCapabilityLearned = async (params: CapabilityLearnedQueryParams) => {
  const { data } = await axiosInstance.get('api/capabilitylearned/query', {
    params,
  });
  return data;
};

/** 执行成功后强化：Confidence += 0.15（上限 1.0），HitCount++ */
export const strengthenCapability = async (id: number) => {
  const { data } = await axiosInstance.post(`api/capabilitylearned/${id}/strengthen`);
  return data;
};

/** 执行失败后降级：Confidence -= 0.3，<0.3 → Status=stale */
export const degradeCapability = async (id: number) => {
  const { data } = await axiosInstance.post(`api/capabilitylearned/${id}/degrade`);
  return data;
};
