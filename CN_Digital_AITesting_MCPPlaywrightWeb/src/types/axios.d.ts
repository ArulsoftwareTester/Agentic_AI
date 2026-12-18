import 'axios';

declare module 'axios' {
  interface AxiosRequestConfig {
    /** 为 true 时响应拦截器不因 Tag≠1 而 reject，由调用方根据 Data 处理 */
    skipTagValidation?: boolean;
  }
}
