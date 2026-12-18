using ModelContextProtocol.Client;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// MCPTools更新相关JOB
    /// </summary>
    public class MCPToolsUpdateJob : IJobTask
    {
        private MCPServerBLL mCPServerBLL = new();
        private MCPToolBLL mCPToolBLL = new();
        public async Task<TData> Start()
        {
            TData obj = new()
            {
                Tag = 1
            };
            await Run();
            return obj;
        }
        /// <summary>
        ///运行MCPTools更新相关J
        /// </summary>
        /// <returns></returns>
        public async Task Run()
        {
            //查询所有的MCPServer
            TData<List<MCPServerEntity>> mCPServerEntityData = await mCPServerBLL.GetList(null);
            foreach (MCPServerEntity mCPServerEntity in mCPServerEntityData.Data)
            {
                //根据MCPServer的URL查询到所有的Tools列表
                IList<McpClientTool> tools = await GetMCPToolsList(mCPServerEntity);
                //查询数据库中已有的McpTools列表
                MCPToolListParam mCPToolListParam = new() { MCPServerId = mCPServerEntity.Id };
                TData<List<MCPToolEntity>> mCPToolEntityData = await mCPToolBLL.GetList(mCPToolListParam);
                foreach (McpClientTool tool in tools)
                {
                    //根据McpTools的名称查询
                    MCPToolEntity mCPToolEntity = mCPToolEntityData.Data.FirstOrDefault(f => f.ToolName == tool.Name);
                    int? version = await GetVersion(tool);
                    //新增
                    if (null == mCPToolEntity)
                    {
                        mCPToolEntity = new MCPToolEntity()
                        {
                            MCPServerId = mCPServerEntity.Id.Value,
                            ToolName = tool.Name,
                            Description = tool.Description,
                            BaseCreateTime = DateTime.Now,
                            Version = version
                        };
                        await mCPToolBLL.SaveForm(mCPToolEntity);
                    }
                    //更新
                    else if (mCPToolEntity.Description != tool.Description)
                    {
                        mCPToolEntity.Description = tool.Description;
                        mCPToolEntity.Version = version;
                        await mCPToolBLL.SaveForm(mCPToolEntity);
                    }
                }
            }
        }
        /// <summary>
        /// 获取McpTools工具列表
        /// </summary>
        /// <returns></returns>
        public async Task<IList<McpClientTool>> GetMCPToolsList(MCPServerEntity mCPServerEntity)
        {

            HttpClientTransport clientTransport = new(new HttpClientTransportOptions()
            {
                Endpoint = new Uri(mCPServerEntity.URL),
                TransportMode = HttpTransportMode.StreamableHttp
            });

            await using McpClient mcpClient = await McpClient.CreateAsync(clientTransport);

            IList<McpClientTool> tools = await mcpClient.ListToolsAsync();
            return tools;
        }
        /// <summary>
        /// 根据描述获取版本
        /// </summary>
        /// <param name="mcpClientTool"></param>
        /// <returns></returns>
        private async Task<int?> GetVersion(McpClientTool mcpClientTool)
        {
            int? version = null;
            if (!string.IsNullOrWhiteSpace(mcpClientTool.Description))
            {
                string[] descriptions = mcpClientTool.Description.Split('\n');
                for (int i = 0; i < descriptions.Length; i++)
                {
                    if (descriptions[i] == "Version:")
                    {
                        if (int.TryParse(descriptions[i + 1], out int versionInt))
                        {
                            version = versionInt;
                        }
                    }
                }
            }
            return version;
        }
    }
}
