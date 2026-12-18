import axiosInstance from './axiosInstance';

export const getSuiteDebugInfo = async (suiteId: string | number, minSeverity: number = 2) => {
  const { data } = await axiosInstance.get('DebugInfo/GetSuiteDebugInfo', {
    params: { suiteId, minSeverity },
  });
  return data;
};

export const getTestCaseDebugInfo = async (testCaseId: string | number, suiteId: string | number, minSeverity: number = 2) => {
  const { data } = await axiosInstance.get('DebugInfo/GetTestCaseDebugInfo', {
    params: { testCaseId, suiteId, minSeverity },
  });
  return data;
};

export const getUnreadCount = async (suiteId: string | number) => {
  const { data } = await axiosInstance.get('DebugInfo/GetUnreadCount', {
    params: { suiteId },
  });
  return data;
};

export const markAsRead = async (entryIds: number[]) => {
  const { data } = await axiosInstance.post('DebugInfo/MarkAsRead', entryIds);
  return data;
};

export const clearSuiteDebugInfo = async (suiteId: string | number) => {
  const { data } = await axiosInstance.post('DebugInfo/ClearSuiteDebugInfo', { suiteId: String(suiteId) });
  return data;
};

export const getDebugInfoLevel = async (suiteId: string | number) => {
  const { data } = await axiosInstance.get('DebugInfo/GetDebugInfoLevel', {
    params: { suiteId },
  });
  return data;
};

export const updateDebugInfoLevel = async (suiteId: string | number, level: number) => {
  const { data } = await axiosInstance.post('DebugInfo/UpdateDebugInfoLevel', {
    SuiteId: suiteId,
    Level: level,
  });
  return data;
};

export const clearRouteCache = async () => {
  const { data } = await axiosInstance.post('DebugInfo/ClearRouteCache');
  return data;
};
