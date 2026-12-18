using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Login Mutex 互斥链查询与管理 API（Spec v1.3 §3 Phase P4）。
    ///
    /// Endpoints:
    /// - GET /LoginMutex/GetChain?runBatchGuid=xxx — 返回登录互斥链可视化数据
    /// - POST /LoginMutex/ForceRelease/{testCaseId} — 手动强制释放指定 case 的登录锁
    /// - GET /LoginMutex/GetConfig — 返回当前 LoginMutex 配置（用于前端显示开关状态）
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class LoginMutexController : ControllerBase
    {
        private readonly LoginMutexTriggerService _loginMutexTriggerService;

        public LoginMutexController(LoginMutexTriggerService loginMutexTriggerService)
        {
            _loginMutexTriggerService = loginMutexTriggerService;
        }

        /// <summary>
        /// 查询指定 batch 的登录互斥链可视化数据。
        /// 返回按 LoginKey 分组的 case 列表，包含每个 case 的运行状态。
        /// </summary>
        /// <param name="runBatchGuid">Batch 标识</param>
        /// <returns>分组后的链表数据</returns>
        [HttpGet]
        public async Task<TData<List<LoginMutexChainView>>> GetChain(string runBatchGuid)
        {
            var obj = new TData<List<LoginMutexChainView>>();
            try
            {
                obj.Data = await _loginMutexTriggerService.GetChainAsync(runBatchGuid);
                obj.Total = obj.Data.Count;
                obj.Tag = 1;
                obj.Message = obj.Total > 0
                    ? $"Found {obj.Total} mutex group(s)"
                    : "No mutex chains found";
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }

        /// <summary>
        /// 手动强制释放卡住的 Deferred(LoginMutex) case（管理员接口）。
        ///
        /// 用途：当事件驱动异常或 ForceReleaseStaleJob 未及时触发时，
        /// 管理员可通过此接口手动释放指定 case 的登录锁。
        /// </summary>
        /// <param name="testCaseId">TestCaseId</param>
        /// <param name="runBatchGuid">Batch 标识（可选，用于日志和定位）</param>
        /// <returns>释放结果</returns>
        [HttpPost("{testCaseId}")]
        public async Task<TData<long>> ForceRelease(long testCaseId, [FromQuery] string runBatchGuid = null)
        {
            var obj = new TData<long>();
            try
            {
                // 直接调用 ForceReleaseStaleAsync(timeoutMinutes=0) 触发即时释放
                // （timeoutMinutes=0 表示无视 BaseModifyTime，立即判定为"超时"）
                var released = await _loginMutexTriggerService.ForceReleaseStaleAsync(timeoutMinutes: 0);

                if (released.Contains(testCaseId))
                {
                    obj.Data = testCaseId;
                    obj.Tag = 1;
                    obj.Message = $"TestCaseId={testCaseId} released";
                }
                else
                {
                    obj.Message = $"TestCaseId={testCaseId} was not in Deferred(LoginMutex) state " +
                                  "(possibly already released by event-driven flow or stale job)";
                }
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }

        /// <summary>
        /// 强制释放所有卡住的 Deferred(LoginMutex) case（管理员接口，按当前配置超时阈值）。
        /// </summary>
        /// <returns>释放的 TestCaseId 列表</returns>
        [HttpPost]
        public async Task<TData<List<long>>> ForceReleaseAllStale()
        {
            var obj = new TData<List<long>>();
            try
            {
                var loginMutexConfig = GlobalContext.FeatureConfig?.LoginMutex;
                var timeoutMinutes = loginMutexConfig?.TimeoutMinutes > 0
                    ? loginMutexConfig.TimeoutMinutes
                    : 30;

                obj.Data = await _loginMutexTriggerService.ForceReleaseStaleAsync(timeoutMinutes);
                obj.Total = obj.Data.Count;
                obj.Tag = 1;
                obj.Message = obj.Total > 0
                    ? $"Released {obj.Total} stale cases"
                    : "No stale cases found";
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }

        /// <summary>
        /// 获取当前 LoginMutex 配置（用于前端显示开关状态）。
        /// </summary>
        /// <returns>当前生效的 LoginMutex 配置</returns>
        [HttpGet]
        public TData<object> GetConfig()
        {
            var obj = new TData<object>();
            try
            {
                var config = GlobalContext.FeatureConfig?.LoginMutex;
                obj.Data = new
                {
                    Enabled = config?.Enabled ?? false,
                    CheckIntervalMinutes = config?.CheckIntervalMinutes ?? 5,
                    TimeoutMinutes = config?.TimeoutMinutes ?? 30
                };
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }
    }
}
