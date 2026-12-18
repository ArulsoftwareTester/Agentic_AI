export const ROUTE_PARAM_KEYS = {
  projectId: 'projectId',
  suiteId: 'suiteId',
  environmentId: 'environmentId',
  page: 'page',
  pageSize: 'pageSize',
  mapType: 'mapType',
} as const;

type SearchLike = URLSearchParams | string | null | undefined;

export interface RouteContextValues {
  projectId?: string | number | null;
  suiteId?: string | number | null;
  environmentId?: string | number | null;
}

export interface CaseDetailUrlParams extends RouteContextValues {
  caseId: string | number;
  page?: string | number | null;
  pageSize?: string | number | null;
  mapType?: string | number | null;
  testCaseName?: string | null;
  testCaseId?: string | null;
  module?: string | null;
  priority?: string | null;
  status?: string | null;
  isAutomation?: string | null;
  libraryId?: string | null;
}

const normalizeValue = (value: unknown): string => {
  if (value === undefined || value === null) return '';
  return String(value).trim();
};

const toSearchParams = (search: SearchLike): URLSearchParams => {
  if (search instanceof URLSearchParams) return new URLSearchParams(search);
  if (!search) return new URLSearchParams();
  return new URLSearchParams(search.startsWith('?') ? search.slice(1) : search);
};

export const getSearchParam = (search: SearchLike, key: string): string => {
  return normalizeValue(toSearchParams(search).get(key));
};

export const getStoredProjectId = (): string => {
  const projectString = localStorage.getItem('selectedProject');
  if (!projectString) return '';

  try {
    const project = JSON.parse(projectString);
    return normalizeValue(project?.Id ?? project?.id ?? project);
  } catch {
    return normalizeValue(projectString);
  }
};

export const persistProjectId = (projectId: string | number | null | undefined) => {
  const normalizedProjectId = normalizeValue(projectId);
  if (!normalizedProjectId) return;
  localStorage.setItem('selectedProject', JSON.stringify(normalizedProjectId));
};

export const getRouteProjectId = (search: SearchLike): string => {
  return getSearchParam(search, ROUTE_PARAM_KEYS.projectId);
};

export const getProjectIdFromUrlOrStorage = (search: SearchLike): string => {
  return getRouteProjectId(search) || getStoredProjectId();
};

export const persistEnvironmentSelection = (
  environmentId: string | number | null | undefined,
  environmentName?: string | null,
) => {
  const normalizedEnvironmentId = normalizeValue(environmentId);
  if (!normalizedEnvironmentId) return;

  sessionStorage.setItem('selectedEnvironmentId', normalizedEnvironmentId);
  if (environmentName !== undefined && environmentName !== null) {
    sessionStorage.setItem('selectedEnvironmentName', String(environmentName));
  }
};

export const mergeSearchParams = (
  baseSearch: SearchLike,
  values: Record<string, unknown>,
): URLSearchParams => {
  const params = toSearchParams(baseSearch);

  Object.entries(values).forEach(([key, value]) => {
    const normalizedValue = normalizeValue(value);
    if (normalizedValue) {
      params.set(key, normalizedValue);
    } else {
      params.delete(key);
    }
  });

  return params;
};

const appendParam = (params: URLSearchParams, key: string, value: unknown) => {
  const normalizedValue = normalizeValue(value);
  if (normalizedValue) params.set(key, normalizedValue);
};

export const buildCaseDetailUrl = ({
  caseId,
  projectId,
  suiteId,
  environmentId,
  page,
  pageSize,
  mapType,
  testCaseName,
  testCaseId,
  module,
  priority,
  status,
  isAutomation,
  libraryId,
}: CaseDetailUrlParams): string => {
  const params = new URLSearchParams();
  appendParam(params, ROUTE_PARAM_KEYS.projectId, projectId);
  appendParam(params, ROUTE_PARAM_KEYS.suiteId, suiteId);
  appendParam(params, ROUTE_PARAM_KEYS.environmentId, environmentId);
  appendParam(params, ROUTE_PARAM_KEYS.page, page);
  appendParam(params, ROUTE_PARAM_KEYS.pageSize, pageSize);
  appendParam(params, ROUTE_PARAM_KEYS.mapType, mapType);
  appendParam(params, 'testCaseName', testCaseName);
  appendParam(params, 'testCaseId', testCaseId);
  appendParam(params, 'module', module);
  appendParam(params, 'priority', priority);
  appendParam(params, 'status', status);
  appendParam(params, 'isAutomation', isAutomation);
  appendParam(params, 'libraryId', libraryId);

  const queryString = params.toString();
  return `/suite/Detail/${caseId}${queryString ? `?${queryString}` : ''}`;
};

export const buildSuiteUrl = ({ projectId, suiteId, environmentId }: RouteContextValues): string => {
  const params = new URLSearchParams();
  appendParam(params, ROUTE_PARAM_KEYS.projectId, projectId);
  appendParam(params, ROUTE_PARAM_KEYS.suiteId, suiteId);
  appendParam(params, ROUTE_PARAM_KEYS.environmentId, environmentId);

  const queryString = params.toString();
  return `/suite${queryString ? `?${queryString}` : ''}`;
};

export const buildGroupPageUrl = ({
  testCaseId,
  projectId,
  suiteId,
  environmentId,
}: RouteContextValues & { testCaseId: string | number }): string => {
  const params = new URLSearchParams();
  appendParam(params, 'testCaseId', testCaseId);
  appendParam(params, ROUTE_PARAM_KEYS.projectId, projectId);
  appendParam(params, ROUTE_PARAM_KEYS.suiteId, suiteId);
  appendParam(params, ROUTE_PARAM_KEYS.environmentId, environmentId);

  return `/groupPage?${params.toString()}`;
};
