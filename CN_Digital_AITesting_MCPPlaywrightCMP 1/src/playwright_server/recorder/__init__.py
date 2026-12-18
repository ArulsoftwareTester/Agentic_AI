"""Interactive Case Recorder — MCP-side recording infrastructure.

Provides:
    - RecordingManager: injects JS event listeners into an existing Playwright
      page, collects user actions (click/input/change), and isolates state per
      runGuid (supports up to 3 concurrent recordings).
    - NLConverter: converts recorded element features into standardized
      TestStepItem[] via LLM (with a deterministic rule-engine fallback).
    - recorder_tools: registers 4 MCP tools (start/stop/get/cleanup) on a
      FastMCP instance.

Architecture:
    recorder/ is a sub-package of playwright_server (no dependency on mcp_server).
    The RecordingManager receives the playwright_controller instance from the
    caller, avoiding circular imports. Tool registration is wired up in
    mcp_server where the FastMCP instance lives.
"""

from .recording_manager import RecordingManager, RecordingState
from .nl_converter import NLConverter, convert_features

__all__ = [
    "RecordingManager",
    "RecordingState",
    "NLConverter",
    "convert_features",
]
