"""
Testing Coworker business tools.

Provides business API-level MCP tools for the Testing Coworker platform
(non-browser operations). Complements the NL browser tools (tools.py).

Currently minimal — the platform's main testing flow uses browser automation
via OneForma executors. Add project-specific API tools here as needed.
"""

from typing import Any
from mcp.server.fastmcp import FastMCP

# FastMCP instance for Testing Coworker business tools
testing_coworker_business_mcp = FastMCP("testing_coworker_business_tools", stateless_http=False)


@testing_coworker_business_mcp.tool()
async def testing_coworker_ping() -> dict:
    """Check Testing Coworker business tools service status."""
    return {"status": "ok", "message": "Testing Coworker business tools service is running"}
