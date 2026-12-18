"""
Intune 业务工具。

意图：
    为 Intune 平台提供业务 API 级别的 MCP 工具（非浏览器操作）。
    与 intune_tools.py（NL 浏览器操作工具）互补，此文件专注于：
    - 后端 API 调用
    - 数据查询/转换
    - 与 Microsoft Graph API 集成

使用方式：
    - 此文件由 mcp_server/__init__.py 自动导入，无需手动注册
    - MCP 端点路由：/intunebusiness（在 main.py 中挂载）
    - 添加工具：用 @intune_business_mcp.tool() 装饰器添加即可

架构关系：
    intune_tools.py (NL浏览器工具) ──→ Playwright 浏览器自动化
    intune_business_tools.py (业务API工具) ──→ 后端 API / 数据操作（本文件）
"""

from typing import Any
import httpx
from mcp.server.fastmcp import FastMCP

# FastMCP 实例，名称 "intune_business_tools" 对应 /intunebusiness 路由
intune_business_mcp = FastMCP("intune_business_tools", stateless_http=False)


@intune_business_mcp.tool()
async def intune_ping() -> dict:
    """Check Intune business tools service status."""
    return {"status": "ok", "message": "Intune business tools service is running"}


# ============ TODO: 在此添加 Intune 平台特有的业务工具 ============
#
# 示例：Microsoft Graph API 集成工具
#
# @intune_business_mcp.tool()
# async def intune_list_managed_devices(filter_query: str = "") -> dict:
#     """List Intune managed devices via Microsoft Graph API.
#
#     Args:
#         filter_query: OData filter query string.
#
#     Returns:
#         List of managed devices.
#     """
#     # 调用 Microsoft Graph API...
#     return {"status": "ok"}

# Constants
NWS_API_BASE = "https://api.weather.gov"
USER_AGENT = "weather-app/1.0"

async def make_nws_request(url: str) -> dict[str, Any] | None:
    """Make a request to the NWS API with proper error handling."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/geo+json"
    }
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=headers, timeout=30.0)
            response.raise_for_status()
            return response.json()
        except Exception:
            return None

def format_alert(feature: dict) -> str:
    """Format an alert feature into a readable string."""
    props = feature["properties"]
    return f"""
    Event: {props.get('event', 'Unknown')}
    Area: {props.get('areaDesc', 'Unknown')}
    Severity: {props.get('severity', 'Unknown')}
    Description: {props.get('description', 'No description available')}
    Instructions: {props.get('instruction', 'No specific instructions provided')}
    """

@intune_business_mcp.tool()
async def get_alerts(state: str) -> str:
    """Get weather alerts for a US state.

    Args:
        state: Two-letter US state code (e.g. CA, NY)
    """
    print(f"get_alerts...{state}")
    url = f"{NWS_API_BASE}/alerts/active/area/{state}"
    data = await make_nws_request(url)

    if not data or "features" not in data:
        return "Unable to fetch alerts or no alerts found."

    if not data["features"]:
        return "No active alerts for this state."

    alerts = [format_alert(feature) for feature in data["features"]]
    return "\n---\n".join(alerts)

@intune_business_mcp.tool()
async def get_forecast(latitude: float, longitude: float) -> str:
    """Get weather forecast for a location.

    Args:
        latitude: Latitude of the location
        longitude: Longitude of the location
    """
    # First get the forecast grid endpoint
    print(f"get_forecast...{latitude},{longitude}")
    points_url = f"{NWS_API_BASE}/points/{latitude},{longitude}"
    points_data = await make_nws_request(points_url)

    if not points_data:
        return "Unable to fetch forecast data for this location."

    # Get the forecast URL from the points response
    forecast_url = points_data["properties"]["forecast"]
    forecast_data = await make_nws_request(forecast_url)

    if not forecast_data:
        return "Unable to fetch detailed forecast."

    # Format the periods into a readable forecast
    periods = forecast_data["properties"]["periods"]
    forecasts = []
    for period in periods[:5]:  # Only show next 5 periods
        forecast = f"""
        {period['name']}:
        Temperature: {period['temperature']}°{period['temperatureUnit']}
        Wind: {period['windSpeed']} {period['windDirection']}
        Forecast: {period['detailedForecast']}
        """
        forecasts.append(forecast)

    return "\n---\n".join(forecasts)