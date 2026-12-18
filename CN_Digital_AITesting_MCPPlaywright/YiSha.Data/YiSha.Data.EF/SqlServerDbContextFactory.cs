using Microsoft.EntityFrameworkCore.Design;
using Microsoft.Extensions.Configuration;
using System.IO;
using System;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Data.EF
{
    public class SqlServerDbContextFactory
        : IDesignTimeDbContextFactory<SqlServerDbContext>
    {
        public SqlServerDbContext CreateDbContext(string[] args)
        {
            // 1. 读取环境
            var environment =
                Environment.GetEnvironmentVariable("ASPNETCORE_ENVIRONMENT")
                ?? "Development";

            // 2. 加载配置文件
            var configuration = new ConfigurationBuilder()
                .SetBasePath(Directory.GetCurrentDirectory())
                .AddJsonFile("appsettings.json", optional: false)
                .AddJsonFile($"appsettings.{environment}.json", optional: true)
                .AddEnvironmentVariables()
                .Build();

            // 3. 读取连接字符串
            var systemConfig = new SystemConfig();
            configuration.GetSection("SystemConfig").Bind(systemConfig);
            var connectionString = systemConfig.DBConnectionString;

            if (string.IsNullOrWhiteSpace(connectionString))
            {
                throw new InvalidOperationException(
                    $"未找到连接字符串，当前环境：{environment}");
            }

            return new SqlServerDbContext(connectionString);
        }
    }
}
