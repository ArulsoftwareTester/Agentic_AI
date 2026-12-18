using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using NUnit.Framework;
using YiSha.Util;

namespace YiSha.UtilTest
{
    /// <summary>
    /// DifyWorkFlowHelper 超时降级测试 — P3.3-LLMTimeout。
    ///
    /// 覆盖点：
    ///   - CallWorkFlowWithTimeout 方法契约（方法存在 + 默认超时 60s）
    ///   - CallWorkFlowWithTimeout 超时返回 ("Timeout", ...)
    ///   - CallWorkFlowWithTimeout 正常响应返回实际状态
    ///   - CallWorkFlowWithTimeout 网络异常返回 ("Error", ...)
    ///   - 边界：timeoutSeconds=0
    /// </summary>
    [TestFixture]
    public class DifyWorkFlowHelperTimeoutTests
    {
        [Test]
        public void CallWorkFlowWithTimeout_MethodExists_WithDefault60s()
        {
            /* 契约验证：CallWorkFlowWithTimeout 方法存在且默认超时 60s
             * 通过反射检查方法签名，避免依赖真实 HTTP 调用 */
            var method = typeof(DifyWorkFlowHelper).GetMethod("CallWorkFlowWithTimeout");
            Assert.IsNotNull(method, "CallWorkFlowWithTimeout 方法应存在");

            var parameters = method.GetParameters();
            Assert.AreEqual(2, parameters.Length, "应有 2 个参数 (PostData, timeoutSeconds)");
            Assert.AreEqual("PostData", parameters[0].Name);
            Assert.AreEqual("timeoutSeconds", parameters[1].Name);
            Assert.AreEqual(60, parameters[1].DefaultValue, "默认超时应为 60s");
        }

        [Test]
        public async Task CallWorkFlowWithTimeout_WithSlowServer_ReturnsTimeout()
        {
            /* 场景：Dify 服务响应超过 1s（测试用 1s 超时）
             * 预期：返回 ("Timeout", "...") */
            using var listener = new HttpListener();
            var port = GetFreePort();
            listener.Prefixes.Add($"http://localhost:{port}/");
            listener.Start();

            try
            {
                // 后台处理请求，但延迟 3s 才响应（超过 1s 超时）
                _ = Task.Run(async () =>
                {
                    try
                    {
                        var ctx = await listener.GetContextAsync();
                        await Task.Delay(3000);  // 模拟 Dify 卡住
                        ctx.Response.StatusCode = 200;
                        var buffer = Encoding.UTF8.GetBytes("{\"data\":{\"outputs\":{\"output\":\"test\"}}}");
                        ctx.Response.ContentLength64 = buffer.Length;
                        ctx.Response.OutputStream.Write(buffer, 0, buffer.Length);
                        ctx.Response.OutputStream.Close();
                    }
                    catch { /* 测试结束时的预期异常 */ }
                });

                var helper = new DifyWorkFlowHelper($"http://localhost:{port}/workflows/run", "test-api-key");
                var result = await helper.CallWorkFlowWithTimeout(new { }, timeoutSeconds: 1);

                Assert.AreEqual("Timeout", result.Status, "1s 超时后应返回 Timeout 状态");
                Assert.IsTrue(result.ResponseStr.Contains("timed out"),
                    $"ResponseStr 应包含 'timed out'，实际：{result.ResponseStr}");
            }
            finally
            {
                listener.Stop();
                listener.Close();
            }
        }

        [Test]
        public async Task CallWorkFlowWithTimeout_WithFastServer_ReturnsOk()
        {
            /* 场景：Dify 服务快速响应（< 1s）
             * 预期：返回 ("OK", 响应体) */
            using var listener = new HttpListener();
            var port = GetFreePort();
            listener.Prefixes.Add($"http://localhost:{port}/");
            listener.Start();

            try
            {
                _ = Task.Run(async () =>
                {
                    try
                    {
                        var ctx = await listener.GetContextAsync();
                        ctx.Response.StatusCode = 200;
                        var buffer = Encoding.UTF8.GetBytes("{\"data\":{\"outputs\":{\"output\":\"dGVzdA==\"}}}");
                        ctx.Response.ContentLength64 = buffer.Length;
                        ctx.Response.OutputStream.Write(buffer, 0, buffer.Length);
                        ctx.Response.OutputStream.Close();
                    }
                    catch { }
                });

                var helper = new DifyWorkFlowHelper($"http://localhost:{port}/workflows/run", "test-api-key");
                var result = await helper.CallWorkFlowWithTimeout(new { }, timeoutSeconds: 10);

                Assert.AreEqual("OK", result.Status, "快速响应应返回实际状态码");
                Assert.IsTrue(result.ResponseStr.Contains("outputs"),
                    $"ResponseStr 应包含 'outputs'，实际：{result.ResponseStr}");
            }
            finally
            {
                listener.Stop();
                listener.Close();
            }
        }

        [Test]
        public async Task CallWorkFlowWithTimeout_WithConnectionRefused_ReturnsError()
        {
            /* 场景：Dify 服务不可达（连接拒绝）
             * 预期：返回 ("Error", ...) 而非 Timeout */
            var port = GetFreePort();
            var helper = new DifyWorkFlowHelper($"http://localhost:{port}/workflows/run", "test-api-key");
            var result = await helper.CallWorkFlowWithTimeout(new { }, timeoutSeconds: 5);

            Assert.AreEqual("Error", result.Status, "连接拒绝应返回 Error 状态");
            Assert.IsFalse(string.IsNullOrEmpty(result.ResponseStr), "Error 时 ResponseStr 不应为空");
        }

        [Test]
        public async Task CallWorkFlowWithTimeout_WithZeroTimeout_ShouldStillWork()
        {
            /* 边界场景：timeoutSeconds=0（立即超时）
             * 预期：要么 Timeout，要么 Error（取决于请求是否发起） */
            using var listener = new HttpListener();
            var port = GetFreePort();
            listener.Prefixes.Add($"http://localhost:{port}/");
            listener.Start();

            try
            {
                _ = Task.Run(async () =>
                {
                    try
                    {
                        var ctx = await listener.GetContextAsync();
                        await Task.Delay(2000);
                        ctx.Response.StatusCode = 200;
                        ctx.Response.OutputStream.Close();
                    }
                    catch { }
                });

                var helper = new DifyWorkFlowHelper($"http://localhost:{port}/workflows/run", "test-api-key");
                var result = await helper.CallWorkFlowWithTimeout(new { }, timeoutSeconds: 0);

                // timeoutSeconds=0 → CancellationTokenSource(TimeSpan.FromSeconds(0)) 立即取消
                Assert.IsTrue(result.Status == "Timeout" || result.Status == "Error",
                    $"timeoutSeconds=0 应返回 Timeout 或 Error，实际：{result.Status}");
            }
            finally
            {
                listener.Stop();
                listener.Close();
            }
        }

        private static int GetFreePort()
        {
            using var l = new System.Net.Sockets.TcpListener(IPAddress.Loopback, 0);
            l.Start();
            var port = ((IPEndPoint)l.LocalEndpoint).Port;
            l.Stop();
            return port;
        }
    }
}
