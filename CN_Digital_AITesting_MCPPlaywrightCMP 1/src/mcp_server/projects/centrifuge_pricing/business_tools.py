"""Centrifuge Pricing business API tools (placeholder)."""

from mcp.server.fastmcp import FastMCP

centrifuge_business_mcp = FastMCP("centrifuge_business_tools", stateless_http=False)


@centrifuge_business_mcp.tool()
async def centrifuge_ping() -> dict:
    """Check Centrifuge business tools service status."""
    return {"status": "ok", "message": "Centrifuge business tools service is running"}
