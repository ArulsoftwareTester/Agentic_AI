import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from 'react-query';
import { ConfigProvider, notification } from 'antd';
import { AppContextProvider } from './context/AppContext';
import AppRoutes from './router';
import { configProviderProps } from './config/antdConfig';
import { startSessionKeepalive } from './utils/sessionKeepalive';
import '@ant-design/v5-patch-for-react-19';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

notification.config({
  placement: 'topRight', // 通知位置
  duration: 4.5, // 默认显示时间
  maxCount: 3, // 最大显示数量
});

function App() {
  React.useEffect(() => {
    startSessionKeepalive();
  }, []);

  return (
    <div className="app-root-shell">
      <QueryClientProvider client={queryClient}>
        <AppContextProvider>
          <BrowserRouter>
            <ConfigProvider {...configProviderProps}>
              <AppRoutes />
            </ConfigProvider>
          </BrowserRouter>
        </AppContextProvider>
      </QueryClientProvider>
    </div>
  );
}

export default App;
