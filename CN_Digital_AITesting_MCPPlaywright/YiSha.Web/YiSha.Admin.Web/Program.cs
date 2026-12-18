using Microsoft.AspNetCore;
using Microsoft.AspNetCore.Hosting;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;
using NLog.Web;
using System;
using System.Diagnostics;
using System.Reflection;
using YiSha.Data.EF;
using YiSha.Util;

namespace YiSha.Admin.Web
{
    public class Program
    {
        public static void Main(string[] args)
        {
            var app = CreateWebHostBuilder(args).Build();
            //站点发布到服务器后启动时根据环境变量指向的配置文件自动迁移数据库，便于自动化发布
            using (var scope = app.Services.CreateScope())
            {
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
                    var logger = scope.ServiceProvider
                        .GetRequiredService<ILogger<Program>>();
                    logger.LogError(ex, "数据库迁移失败");
                }
            }
            app.Run();
        }

        public static IWebHostBuilder CreateWebHostBuilder(string[] args) =>
            WebHost.CreateDefaultBuilder(args)
                   .UseUrls("http://*:5000")
                   .UseStartup<Startup>()
                   .ConfigureLogging(logging =>
                   {
                       logging.ClearProviders();
                       logging.SetMinimumLevel(LogLevel.Trace);
                   }).UseNLog();
    }
}
