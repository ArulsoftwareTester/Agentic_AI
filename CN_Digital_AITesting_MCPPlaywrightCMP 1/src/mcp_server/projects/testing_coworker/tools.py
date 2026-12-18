"""
Testing Coworker NL tools (browser operations).

Phase M (MCP Project Routing): This module owns the FastMCP instance for the
testing_coworker project. NL browser tools are registered via the shared
register_nl_tools() registry so they stay in sync with the other projects.

Project routing in nl_tools_registry.py routes effective_project == "testing_coworker"
to the project-isolated executors under projects/testing_coworker/ (page_executor,
form_executor, table_executor, modal_executor), each backed by a project-isolated
.py.tpl template under templates/.

The Testing Coworker platform (localhost:5173) is a React + TypeScript + Tailwind SPA:
- Login page (/login)
- Home page (/home) with Recent Activity and AI Native Project Host sections
- ProjectHost list/detail pages
- TestCase management pages
- Library, Suite, BatchRun pages

MCP endpoint routing: /testing_coworker (mounted in main.py).
"""

from mcp.server.fastmcp import FastMCP

from ...nl_tools_registry import register_nl_tools

# FastMCP instance, name "testing_coworker_tools" maps to /testing_coworker route
testing_coworker_mcp = FastMCP("testing_coworker_tools", stateless_http=False)

# Register shared NL tools (fill_input, click_button, verify_text, structured_intent_executor, etc.)
# Project routing inside structured_intent_executor routes effective_project == "testing_coworker"
# to testing_coworker_*executor (project-isolated templates).
register_nl_tools(testing_coworker_mcp, project="testing_coworker")
