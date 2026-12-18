import axios from 'axios';
import { notification } from 'antd';
import { LOCALSTORAGE_USER } from '@/constants';

const baseURL = import.meta.env.VITE_API_BASE_URL;

const axiosInstance = axios.create({
  baseURL: baseURL,
  timeout: 900000,
});

let isLoggingOut = false;

const handleLogout = () => {
  if (isLoggingOut) return;
  isLoggingOut = true;
  localStorage.removeItem(LOCALSTORAGE_USER);
  window.location.href = '/login';
  setTimeout(() => {
    isLoggingOut = false;
  }, 3000);
};

axiosInstance.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem(LOCALSTORAGE_USER);
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  },
);

axiosInstance.interceptors.response.use(
  (response) => {
    try {
      // skipAuthValidation: keepalive 等心跳请求跳过 AUTH.EXPIRED 检查，
      // 避免 F5 刷新后首个请求因 session 过期而立即触发登出
      const skipAuth = (response.config as { skipAuthValidation?: boolean }).skipAuthValidation === true;

      if (!skipAuth && response.data && typeof response.data === 'object' && 'Message' in response.data) {
        const msg: string = response.data.Message || '';
        const code: string = response.data.MessageCode || '';
        // Backend returns HTTP 200 with Tag=0 + "Not logged in" message (not HTTP 401).
        // Must check message content regardless of HTTP status to catch session expiry.
        const isAuthExpired =
          code === 'AUTH.EXPIRED' ||
          msg.includes('login expired') ||
          msg.includes('not logged in') ||
          msg.includes('Not logged in');
        if (isAuthExpired) {
          handleLogout();
          const error = new Error(msg);
          (error as any).response = response;
          (error as any).messageCode = code;
          return Promise.reject(error);
        }
      }

      const skipTag = (response.config as { skipTagValidation?: boolean }).skipTagValidation === true;
      if (skipTag) {
        return response;
      }
      if (response.data && typeof response.data === 'object') {
        if ('Tag' in response.data) {
          if (response.data.Tag === 1) {
            return response;
          } else {
            const errorMessage = response.data.Message || response.data.Description || 'Operation failed';
            const error = new Error(errorMessage);
            (error as any).response = response;
            (error as any).debugInfo = response.data.DebugInfo || null;
            (error as any).messageCode = response.data.MessageCode || null;

            return Promise.reject(error);
          }
        }
      }
    } catch (error) {
      console.error('Response processing error:', error);
      return response;
    }
    return response;
  },
  (error) => {
    let errorMessage = '';
    const config = error.config || {};
    const isSilent = config.silent === true;

    if (error.response) {
      switch (error.response.status) {
        case 400:
          errorMessage = '请求参数错误';
          break;
        case 401:
          errorMessage = '未授权，请重新登录';
          // skipAuthValidation 的请求（如 keepalive）不触发登出
          if (config.skipAuthValidation !== true) {
            const authCode = error.response.data?.MessageCode || '';
            const authMsg = error.response.data?.Message || '';
            const isAuthError = authCode === 'AUTH.EXPIRED' || 
              authMsg.includes('login expired') || 
              authMsg.includes('not logged in') || 
              authMsg.includes('Not logged in');
            if (isAuthError) {
              handleLogout();
            }
          }
          break;
        case 403:
          errorMessage = '拒绝访问';
          break;
        case 404:
          errorMessage = '请求的资源不存在';
          break;
        case 500:
          errorMessage = '服务器内部错误';
          break;
        case 502:
          errorMessage = '网关错误';
          break;
        case 503:
          errorMessage = '服务不可用';
          break;
        case 504:
          errorMessage = '网关超时';
          break;
        default:
          errorMessage = `连接错误 ${error.response.status}`;
      }
    }
    else if (error.request) {
      if (error.message.includes('timeout')) {
        errorMessage = '请求超时，请检查网络连接';
      } else {
        errorMessage = '网络错误，请检查网络连接';
      }
    }
    else {
      errorMessage = '请求发送失败';
    }

    if (!isSilent) {
      notification.error({
        message: 'Request Error',
        description: errorMessage,
        duration: 4.5,
      });
    }

    return Promise.reject(error);
  },
);

// MCP (Python, port 8002) direct channel — spec add-dual-mode-principle-and-fix-harness-data
// Task 6.2 (Plan A): harness-artifact / narrative-journey / delta-run /
// llm-usage calls bypass the C# WebAPI instance entirely: no Tag-envelope
// validation, no Authorization header, no logout interception, no error
// notifications (callers handle errors, incl. the expected 404 empty states).
// Base URL is env-configurable (VITE_MCP_BASE_URL) with the historical
// hardcoded default as fallback.
const mcpBaseURL = import.meta.env.VITE_MCP_BASE_URL || 'http://localhost:8002';

export const mcpAxiosInstance = axios.create({
  baseURL: mcpBaseURL,
  timeout: 60000,
});

export default axiosInstance;
