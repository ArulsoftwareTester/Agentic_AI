import axiosInstance from './axiosInstance';
import type { Response } from '@/types/api';

/**
 * Appium 设备路由配置 API (spec: appium-device-routing-by-role-design §3.3/§3.4)。
 * 挂后端 TestCaseController Device Config region，响应统一 {Tag, Data|Message}
 * （Tag 校验由 axiosInstance 拦截器统一处理：Tag!==1 直接 reject）。
 *
 * 注意：后端 Id 为 long（雪花 ID），经 StringJsonConverter 序列化为字符串
 * 返回——前端全程用 string 持有，避免 JS Number 精度丢失；POST 请求体里
 * 直接回传该字符串（JSON.NET 反序列化 long 兼容字符串形态）。
 */

/** 单条 Role 级设备路由配置（字段与 TestCaseDeviceConfigEntity 同名 PascalCase）。 */
export interface DeviceConfigItem {
  Id: string;
  RoleId: string;
  AppiumServerUrl: string;
  DeviceUdid: string | null;
  DeviceName: string | null;
  PlatformVersion: string | null;
  DefaultAppPackage: string | null;
  ExtraCapabilitiesJson: string | null;
  IsActive: boolean;
  BaseCreateTime?: string;
  BaseModifyTime?: string;
}

/** 保存请求体（Id=0/空 = 新建，>0 = 编辑）。 */
export interface SaveDeviceConfigPayload {
  Id: string | number;
  RoleId: string;
  AppiumServerUrl: string;
  DeviceUdid?: string;
  DeviceName?: string;
  PlatformVersion?: string;
  DefaultAppPackage?: string;
  ExtraCapabilitiesJson?: string;
  IsActive: boolean;
}

/** 连通性测试结果（TestDeviceConfigConnectivity.Data）。 */
export interface DeviceConfigConnectivityResult {
  /** server /status 是否可达 */
  reachable: boolean;
  /** Appium server 版本（status.build.version，未知为 null） */
  version: string | null;
  /** 目标 udid 是否被活动 session 占用；null = 未提供 udid 或探测未执行 */
  udidBusy: boolean | null;
  /** 失败原因（可达时为 null） */
  detail: string | null;
}

// GET /TestCase/GetDeviceConfigList?keyword=&includeInactive= — 配置列表，
// keyword 按 RoleId 子串过滤；includeInactive=false 时仅返回启用行。
export const getDeviceConfigList = (params: {
  keyword?: string;
  includeInactive?: boolean;
}): Promise<{ data: Response<DeviceConfigItem[]> }> => {
  return axiosInstance.get('/TestCase/GetDeviceConfigList', { params });
};

// GET /TestCase/GetDeviceConfig?id= 或 ?roleId= — 单条详情（ExtraCapabilitiesJson 原文回显）。
export const getDeviceConfig = (params: {
  id?: string;
  roleId?: string;
}): Promise<{ data: Response<DeviceConfigItem> }> => {
  return axiosInstance.get('/TestCase/GetDeviceConfig', { params });
};

// POST /TestCase/SaveDeviceConfig — Upsert：Id=0 新建、Id>0 编辑。
export const saveDeviceConfig = (
  payload: SaveDeviceConfigPayload
): Promise<{ data: Response<{ id: string; roleId: string }> }> => {
  return axiosInstance.post('/TestCase/SaveDeviceConfig', payload);
};

// POST /TestCase/DeleteDeviceConfig — 软删（BaseIsDelete=1）。
export const deleteDeviceConfig = (
  id: string
): Promise<{ data: Response<{ id: string; deleted: boolean }> }> => {
  return axiosInstance.post('/TestCase/DeleteDeviceConfig', { Id: id });
};

// POST /TestCase/SetDeviceConfigActive — 启用/停用切换（停用 = 路由降级回默认链）。
export const setDeviceConfigActive = (
  id: string,
  isActive: boolean
): Promise<{ data: Response<{ id: string; isActive: boolean }> }> => {
  return axiosInstance.post('/TestCase/SetDeviceConfigActive', { Id: id, IsActive: isActive });
};

// POST /TestCase/TestDeviceConfigConnectivity — 连通性测试：GET {server}/status
// (W3C, 5s 超时) + udid 非空时 GET {server}/sessions 检查占用。
export const testDeviceConfigConnectivity = (
  appiumServerUrl: string,
  deviceUdid?: string
): Promise<{ data: Response<DeviceConfigConnectivityResult> }> => {
  return axiosInstance.post('/TestCase/TestDeviceConfigConnectivity', {
    AppiumServerUrl: appiumServerUrl,
    DeviceUdid: deviceUdid || undefined,
  });
};
