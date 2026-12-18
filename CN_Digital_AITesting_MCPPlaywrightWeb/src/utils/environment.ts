import { GetListJsonEnvironment } from '@/api/projectApi';
import { persistEnvironmentSelection } from './routeContext';

export interface ResolvedEnvironment {
  id: string;
  name: string;
  raw: any;
}

const SELECTED_ENVIRONMENT_ID_KEY = 'selectedEnvironmentId';
const SELECTED_ENVIRONMENT_NAME_KEY = 'selectedEnvironmentName';

export const getProjectIdValue = (project: any): string | number => {
  if (project && typeof project === 'object') {
    return project.Id ?? project.id ?? 0;
  }

  return project ?? 0;
};

const getStoredEnvironmentId = () => sessionStorage.getItem(SELECTED_ENVIRONMENT_ID_KEY) || '';

const persistEnvironment = (environment: ResolvedEnvironment) => {
  persistEnvironmentSelection(environment.id, environment.name);
};

export const resolveSelectedEnvironment = async (
  project: any,
  preferredEnvironmentId?: string | number | null,
): Promise<ResolvedEnvironment | null> => {
  const projectId = getProjectIdValue(project);
  const envResponse = await GetListJsonEnvironment({ projectId });
  const envList = Array.isArray(envResponse?.data?.Data) ? envResponse.data.Data : [];

  if (envList.length === 0) {
    sessionStorage.removeItem(SELECTED_ENVIRONMENT_ID_KEY);
    sessionStorage.removeItem(SELECTED_ENVIRONMENT_NAME_KEY);
    return null;
  }

  const storedEnvId = preferredEnvironmentId ? String(preferredEnvironmentId) : getStoredEnvironmentId();
  const storedEnv = envList.find((env: any) => String(env?.Id) === String(storedEnvId));
  const defaultEnv = envList.find((env: any) => env?.IsDefault === true);
  const selectedEnv = storedEnv || defaultEnv || envList[0];

  const resolvedEnvironment = {
    id: String(selectedEnv.Id || ''),
    name: String(selectedEnv.EnvironmentName || selectedEnv.Name || ''),
    raw: selectedEnv,
  };

  if (!resolvedEnvironment.id) {
    return null;
  }

  persistEnvironment(resolvedEnvironment);
  return resolvedEnvironment;
};
