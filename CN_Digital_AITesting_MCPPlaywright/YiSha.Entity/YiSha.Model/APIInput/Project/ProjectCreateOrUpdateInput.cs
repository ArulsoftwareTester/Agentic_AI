using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Model.APIInput.Project
{
    public class ProjectCreateOrUpdateInput
    {
        /// <summary>
        /// Id
        /// </summary>

        public string Id { get; set; }
        /// <summary>
        /// 名称
        /// </summary>
        public string Name { get; set; }
        /// <summary>
        /// 描述
        /// </summary>
        public string Description { get; set; }
        /// <summary>
        /// 是否启用
        /// </summary>
        public bool IsInUse { get; set; }
        [Obsolete("已废弃，改用 appsettings.json Orchestrator:MCP:BaseUrl 配置")]
        public string McpBaseUrl { get; set; }
        [Obsolete("已废弃，改用 appsettings.json Orchestrator:MCP:OneFormaMcpEndpoint 配置")]
        public string OneFormaMcpEndpoint { get; set; }
        /// <summary>
        /// Unified MCP entry endpoint. Under single-MCP-endpoint internal routing, this field represents the unified MCP server URL for all platforms (Web/Android/iOS).
        /// </summary>
        public string PlaywrightMcpEndpoint { get; set; }
        /// <summary>
        /// 项目级 App 渠道配置 JSON（{"appPlatform":"web|android|ios","appiumServerUrl":"..."}）。
        /// 业务含义：项目级默认平台 + Appium server 覆盖（创建用例抽屉默认值来源）。
        /// 不传（null）= 不修改既有配置；新建时 null 即存 null。
        /// </summary>
        public string AppSettingsJson { get; set; }
    }
}
