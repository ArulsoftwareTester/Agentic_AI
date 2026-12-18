import axiosInstance from '@/api/axiosInstance';
import { LOCALSTORAGE_USER } from '@/constants';

const KEEPALIVE_INTERVAL = 5 * 60 * 1000; // 5 minutes

let keepaliveTimer: ReturnType<typeof setInterval> | null = null;

const ping = async () => {
  const token = localStorage.getItem(LOCALSTORAGE_USER);
  if (!token) return;

  try {
    await axiosInstance.get('/Project/Get', {
      ...({ silent: true, skipTagValidation: true, skipAuthValidation: true } as any),
    });
  } catch {
    // Ignore errors — keepalive is best-effort
  }
};

export const startSessionKeepalive = () => {
  if (keepaliveTimer) clearInterval(keepaliveTimer);

  // 启动时立即 ping 一次，刷新后端 session，防止 F5 后首个业务请求触发 AUTH.EXPIRED
  ping();

  keepaliveTimer = setInterval(ping, KEEPALIVE_INTERVAL);

  const handleVisibilityChange = () => {
    if (document.visibilityState === 'visible') {
      ping();
    }
  };

  document.addEventListener('visibilitychange', handleVisibilityChange);

  return () => {
    if (keepaliveTimer) {
      clearInterval(keepaliveTimer);
      keepaliveTimer = null;
    }
    document.removeEventListener('visibilitychange', handleVisibilityChange);
  };
};
