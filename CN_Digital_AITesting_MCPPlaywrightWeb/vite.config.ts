import { defineConfig, splitVendorChunkPlugin, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig(({ mode }) => {
  // 根据 mode 加载对应的环境变量
  const env = loadEnv(mode, process.cwd(), '');
  
  // 获取 API 基础 URL，默认为开发环境
  const apiBaseUrl = env.VITE_API_BASE_URL || 'http://localhost:8080/api';
  const proxyTarget = env.VITE_PROXY_TARGET || 'http://159.27.51.86';
  
  console.log(`当前环境: ${env.VITE_ENV_NAME || 'development'}`);
  console.log(`API 地址: ${apiBaseUrl}`);
  
  return {
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },
    plugins: [react(), splitVendorChunkPlugin()],
    build: {
      rollupOptions: {
        output: {
          manualChunks: undefined
        },
      },
      chunkSizeWarningLimit: 1000,
    },
    css: {
      modules: {
        localsConvention: 'camelCase',
        generateScopedName: '[name]__[local]___[hash:base64:5]',
      },
      preprocessorOptions: {
        less: {
          javascriptEnabled: true,
        },
      },
    },
    server: {
      proxy: {
        '/api': {
          target: proxyTarget,
          changeOrigin: true,
          rewrite: (path) => path.replace(/^\/api/, ''),
        },
      },
    },
    // 在构建时注入环境变量
    define: {
      'import.meta.env.VITE_API_BASE_URL': JSON.stringify(apiBaseUrl),
      'import.meta.env.VITE_ENV_NAME': JSON.stringify(env.VITE_ENV_NAME || 'development'),
    },
  };
});