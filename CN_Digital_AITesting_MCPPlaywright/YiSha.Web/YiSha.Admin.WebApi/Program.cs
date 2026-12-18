using Microsoft.AspNetCore;
using Microsoft.AspNetCore.Hosting;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using NLog.Web;
using System.Diagnostics;
using System.Reflection;
using System;
using System.Threading.Tasks;
using YiSha.Data.EF;
using YiSha.Util;
using Microsoft.EntityFrameworkCore;

namespace YiSha.Admin.WebApi
{
    public class Program
    {
        public static void Main(string[] args)
        {
            // P-Fix-UnobservedTask: prevent unobserved task exceptions from crashing the process.
            // Fire-and-forget tasks (e.g. AsyncTaskHelper.StartTask → LogApiBLL.SaveForm) that
            // throw exceptions will be observed here instead of terminating the host.
            TaskScheduler.UnobservedTaskException += (sender, eventArgs) =>
            {
                LogHelper.Error(eventArgs.Exception);
                eventArgs.SetObserved();
            };

            var app = CreateWebHostBuilder(args).Build();
            //站点发布到服务器后启动时根据环境变量指向的配置文件自动迁移数据库，便于自动化发布
            using (var scope = app.Services.CreateScope())
            {
                var logger = scope.ServiceProvider
                        .GetRequiredService<ILogger<Program>>();
                var environment =
                Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT")
                ?? "Development";
                logger.LogWarning(environment);
                try
                {
                    //Debug 模式开发调试时不自动迁移数据库避免误操作
                    var assembly = Assembly.GetExecutingAssembly();
                    var attributes = assembly.GetCustomAttributes(typeof(DebuggableAttribute), false);
                    var d = (DebuggableAttribute)attributes[0];
                    if (!d.IsJITTrackingEnabled)
                    {
                        var connectionString = GlobalContext.SystemConfig.DBConnectionString;
                        var db = new SqlServerDbContext(connectionString);
                        db.Database.Migrate();
                    }
                }
                catch (Exception ex)
                {
                    // 记录日志，不要让站点直接崩
                    logger.LogError(ex, "数据库迁移失败");
                }
            }
            app.Run();
        }

        public static IWebHostBuilder CreateWebHostBuilder(string[] args) =>
            WebHost.CreateDefaultBuilder(args)
                   .UseUrls(Environment.GetEnvironmentVariable("ASPNETCORE_URLS") ?? "http://*:5001")
                   .UseStartup<Startup>()
                   .ConfigureLogging(logging =>
                   {
                       logging.ClearProviders();
                       logging.SetMinimumLevel(LogLevel.Trace);
                   }).UseNLog();
    }
}
