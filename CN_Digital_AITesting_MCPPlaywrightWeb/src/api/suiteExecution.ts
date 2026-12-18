import axiosInstance from './axiosInstance';

export const getExecutionPlan = async (suiteId: string, batchRunId?: string) => {
  const { data } = await axiosInstance.get(`/Suite/GetExecutionPlan`, {
    params: { suiteId, batchRunId },
  });

  return data.Data;
};

export const getGlobalVariables = async (suiteId: string) => {
  const { data } = await axiosInstance.get(`/Suite/GetGlobalVariables`, {
    params: { suiteId },
  });

  return data.Data;
};

export const saveGlobalVariable = async (suiteId: string, variables: any) => {
  const { data } = await axiosInstance.post(`/Suite/SaveGlobalVariable?suiteId=${suiteId}`, variables);
  return data.Data;
};

export const resetGlobalVariables = async (suiteId: string) => {
  const { data } = await axiosInstance.post(`/Suite/ResetGlobalVariables?suiteId=${suiteId}`);
  return data.Data;
};

export const deleteGlobalVariable = async (suiteId: string, userVarName: string) => {
  const { data } = await axiosInstance.post(`/Suite/DeleteGlobalVariable?suiteId=${suiteId}&userVarName=${encodeURIComponent(userVarName)}`);
  return data.Data;
};

export const getVariableTrace = async (suiteId: number | string) => {
  const { data } = await axiosInstance.get(`/Suite/GetVariableTrace`, {
    params: { suiteId: String(suiteId) },
    silent: true,
  } as any);
  return data.Data;
};
