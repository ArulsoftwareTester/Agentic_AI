/**
 * useProjectDefaultPlatform — P0-4 创建默认值继承。
 *
 * 读取当前项目的 App 渠道配置（Project Setting 保存的 AppSettingsJson：
 * {appPlatform: "web"|"android"|"ios", appiumServerUrl}），映射为
 * CreateTestCaseDrawer 的 defaultPlatform：
 *   "android" → TEST_PLATFORM.ANDROID_NATIVE(1)
 *   "ios"     → TEST_PLATFORM.IOS_NATIVE(3)
 *   "web"/未配置/解析失败 → undefined（抽屉内部回落 Web=0，保证既有旅程 diff=0）
 *
 * 项目列表复用 ProjectSelector 的取数逻辑与 react-query 缓存 key（['ProjectList', userId]），
 * 不额外发请求、不新建 store；当前项目 Id 沿用各页面既有的 localStorage 'selectedProject' 链路。
 */
import { useQuery } from 'react-query';
import { getProjectList } from '@/api/projectApi';
import { useAppContext } from '@/context/AppContext';
import type { User } from '@/types/user';
import { TEST_PLATFORM } from '@/constants';

// 项目列表项（仅声明本 hook 关心的字段）
interface ProjectListItem {
  Id: string;
  AppSettingsJson?: string | null;
  [key: string]: any;
}

/** 与 ProjectSelector.fetchData 一致的项目列表取数：admin 全量，普通用户按 ProjectIds 过滤（返回保持原先的宽松数组类型） */
export const fetchProjectListForUser = async (user: User | null): Promise<any[]> => {
  if (!user) return [];
  const { data } = await getProjectList();
  if (user.UserName === 'admin') {
    return data.Data;
  }
  const projectIds = user.ProjectIds?.split(',') || [];
  const idSet = new Set(projectIds);
  return data.Data.filter((item: ProjectListItem) => idSet.has(item.Id));
};

export function useProjectDefaultPlatform(): number | undefined {
  const { user } = useAppContext();

  // 与 ProjectSelector 共享同一 query key → 命中同一份缓存（ProjectSelector 挂载于 Layout 顶栏）
  const { data } = useQuery(['ProjectList', user?.UserId], () => fetchProjectListForUser(user), {
    enabled: !!user,
    staleTime: 5 * 60 * 1000,
    cacheTime: 10 * 60 * 1000,
  });

  // 当前选中项目 Id（与页面既有取值链路一致）
  const projectString = localStorage.getItem('selectedProject');
  if (!projectString || !data || data.length === 0) return undefined;

  let selectedProjectId: string | null = null;
  try {
    selectedProjectId = JSON.parse(projectString);
  } catch {
    return undefined;
  }

  const project = data.find((item: ProjectListItem) => item.Id === selectedProjectId);
  const raw = project?.AppSettingsJson;
  if (!raw) return undefined;

  try {
    const parsed = JSON.parse(raw);
    const appPlatform = parsed && typeof parsed === 'object' ? parsed.appPlatform : null;
    if (appPlatform === 'android') return TEST_PLATFORM.ANDROID_NATIVE;
    if (appPlatform === 'ios') return TEST_PLATFORM.IOS_NATIVE;
    return undefined; // "web"/未知值 → 不传，抽屉回落 Web(0)
  } catch {
    return undefined; // 畸形 JSON → 不传
  }
}
