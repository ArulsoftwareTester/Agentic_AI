import axiosInstance from './axiosInstance';

/**
 * ElementAliasDictionary (EAD) API
 * 元素别名字典 — auto-healing 前端接口
 */

export interface ElementAliasDictionaryEntity {
  Id?: string;
  ProjectId: string;
  Alias: string;
  ActualLabel: string;
  Context?: string;
  DomSignature?: string;
  HitCount?: number;
  SuccessCount?: number;
  FailureCount?: number;
  IsManual?: number;
  Source?: string;
  Remark?: string;
}

export interface ElementAliasListParam {
  ProjectId: string;
  Alias?: string;
  ActualLabel?: string;
  Context?: string;
  Source?: string;
  IsManual?: number | null;
  Page?: number;
  Rows?: number;
}

export interface ElementAliasSmartMatchParam {
  ProjectId: string;
  Alias: string;
  Context?: string;
  IncludeDomSignature?: boolean;
  DomSignature?: string;
}

export interface ElementAliasAutoLearnParam {
  ProjectId: string;
  Alias: string;
  ActualLabel: string;
  Context?: string;
  DomSignature?: string;
  FailureType?: string;
}

// 获取 EAD 列表（分页）
export const getElementAliasList = (params: ElementAliasListParam) => {
  return axiosInstance.post('/ElementAliasDictionary/GetList', params);
};

// 获取单条记录
export const getElementAlias = (id: string) => {
  return axiosInstance.get('/ElementAliasDictionary/Get', { params: { id } });
};

// 删除（软删除）
export const deleteElementAlias = (ids: string) => {
  return axiosInstance.post('/ElementAliasDictionary/Del', null, { params: { ids } });
};

// 创建或更新（人工录入 → IsManual=1，高置信度）
export const createOrUpdateElementAlias = (entity: ElementAliasDictionaryEntity) => {
  return axiosInstance.post('/ElementAliasDictionary/CreateOrUpdate', entity);
};

// Smart Match（P2.5）：测试人员输入 alias，返回候选匹配列表
export const smartMatchElementAlias = (params: ElementAliasSmartMatchParam) => {
  return axiosInstance.post('/ElementAliasDictionary/SmartMatch', params);
};

// 自动学习上报（P3）：执行器探路成功后调用
export const autoLearnElementAlias = (params: ElementAliasAutoLearnParam) => {
  return axiosInstance.post('/ElementAliasDictionary/AutoLearn', params);
};
