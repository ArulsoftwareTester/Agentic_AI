import json
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from src.playwright_server.playwright_manager import AsyncPlaywrightController
from typing import Dict, Any
import uvicorn
import base64
from ..log import logger

app = FastAPI()
playwright_controller = AsyncPlaywrightController()


class LoginRequest(BaseModel):
    browser_id: str
    config: str
    isMonitor: int
    runGuid: str | None = None

class HomePageRequest(BaseModel):
    browser_id: str
    homepageUrl: str
    isMonitor: int
    runGuid: str | None = None
    sessionKey: str | None = None

# 添加Ping接口
@app.get("/api/ping")
async def ping():
    return {"status": "ok", "message": "Service is running"}


# P5 (v6 Spec): Expose current template hash for FastPath stale-cache detection.
# Called by C# OrchestratorEngine at run start to fetch the current MCP-side
# template hash. The hash is then passed to CapabilityLearnedService.QueryAsync
# to filter out cached capabilities whose stored hash differs from the current
# one (forces re-sediment when templates change).
# Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
@app.get("/api/template_hash")
async def get_template_hash():
    try:
        from src.mcp_server.template_base import (
            get_current_template_hash,
            list_registered_templates,
        )
        return {
            "status": "ok",
            "template_hash": get_current_template_hash(),
            "registered_templates": [
                {"context": ctx, "hash": h} for ctx, h in list_registered_templates()
            ],
        }
    except Exception as e:
        logger.error(f"get_template_hash failed: {e}")
        return {
            "status": "error",
            "template_hash": "",
            "error": str(e),
        }


@app.post("/api/login", response_model=Dict[str, Any], status_code=201)
async def login(request: LoginRequest):
    try:
        return await playwright_controller.login_to_site(
            request.browser_id, request.config, request.isMonitor,
            runGuid=request.runGuid or request.browser_id)
    except Exception as e:
        logger.error(f"login 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': request.browser_id,
            'html': None,
            'error': str(e)
        }

@app.post("/api/login_flow", response_model=Dict[str, Any], status_code=201)
async def login_flow(request: LoginRequest):
    """Flow project login entry - currently reuses login logic"""
    try:
        return await playwright_controller.login_to_site(
            request.browser_id, request.config, request.isMonitor,
            runGuid=request.runGuid or request.browser_id)
    except Exception as e:
        logger.error(f"login_flow 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': request.browser_id,
            'html': None,
            'error': str(e)
        }

@app.post("/api/login_intune", response_model=Dict[str, Any], status_code=201)
async def login_intune(request: LoginRequest):
    """Intune project login entry - currently reuses login logic"""
    try:
        return await playwright_controller.login_to_site(
            request.browser_id, request.config, request.isMonitor,
            runGuid=request.runGuid or request.browser_id)
    except Exception as e:
        logger.error(f"login_intune 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': request.browser_id,
            'html': None,
            'error': str(e)
        }

@app.post("/api/open_homepage", response_model=Dict[str, Any], status_code=201)
async def open_homepage(request: HomePageRequest):
    try:
        return await playwright_controller.open_homepage(
            request.browser_id, request.homepageUrl, request.isMonitor,
            runGuid=request.runGuid or request.browser_id,
            sessionKey=request.sessionKey or request.browser_id)
    except Exception as e:
        logger.error(f"Open_HomePage 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': request.browser_id,
            'html': None,
            'error': str(e)
        }

@app.get("/api/close_browser/{browser_id}", response_model=Dict[str, Any])
async def close_browser(browser_id: str, isMonitor: int = 1):
    try:
        path = await playwright_controller.close_browser(browser_id, isMonitor, runGuid=browser_id)
        return {'status': 'success', 'result': path, 'browser_id': browser_id, 'error': None}
    except Exception as e:
        logger.error(f"close_browser 处理过程中出错: {e}")
        return {'status': 'error', 'result': "close error", 'browser_id': browser_id, 'error': str(e)}

@app.get("/api/session_status", response_model=Dict[str, Any])
async def session_status():
    """Debug endpoint: return SessionPool status for all active sessions."""
    try:
        pool = playwright_controller.session_pool
        runGuid_map = playwright_controller.runGuid_to_session
        sessions = {}
        for key, session in pool.items():
            sessions[key] = {
                'state': session.state.name,
                'ref_count': session.ref_count,
                'pages': list(session.pages.keys()),
                'orphaned_pages': list(session.orphaned_pages),
                'videos_count': sum(len(v) for v in session.videos.values()),
                'created_at': session.created_at,
                'last_access_time': session.last_access_time,
                'browser_connected': session.browser.is_connected() if session.browser else False,
            }
        return {
            'status': 'ok',
            'session_count': len(pool),
            'runGuid_count': len(runGuid_map),
            'sessions': sessions,
            'runGuid_to_session': runGuid_map,
        }
    except Exception as e:
        logger.error(f"session_status error: {e}")
        return {'status': 'error', 'error': str(e)}

# 定义请求体模型
class ExecuteScriptRequest(BaseModel):
    browser_id: str
    code: str
    isMonitor: int


@app.post("/api/execute_script", response_model=Dict[str, Any], status_code=201)
async def execute_script(request: ExecuteScriptRequest):
    try:
        decoded_bytes = base64.b64decode(request.code)
        decoded_str = decoded_bytes.decode('utf-8')
        return await playwright_controller.execute_script(
            request.browser_id, decoded_str, request.isMonitor,
            runGuid=request.browser_id)
    except Exception as e:
        logger.error(f"execute_script 处理过程中出错: {e}")
        return {
            'status': 'error',
            'browser_id': request.browser_id,
            'html': None,
            'error': str(e)
        }


@app.get("/api/capability_gaps", response_model=Dict[str, Any])
async def capability_gaps():
    """Debug endpoint: return aggregated capability gaps detected by ActionCodegen.

    Returns:
        {
            "aggregated": {context: {action: count}},
            "recent": [{context, action, target_type, ...}, ...]
        }
    """
    from src.mcp_server.action_codegen import get_capability_gaps, get_capability_gap_recent
    return {
        "aggregated": get_capability_gaps(),
        "recent": get_capability_gap_recent(),
    }


@app.post("/api/capability_gaps/reset", response_model=Dict[str, Any])
async def capability_gaps_reset():
    """Clear in-memory capability gap records (debug only)."""
    from src.mcp_server.action_codegen import reset_capability_gaps
    reset_capability_gaps()
    return {"status": "ok", "message": "capability gaps cleared"}


# P9 (v6 Spec): Helper Manifest Visualization endpoint.
# Returns merged payload of helper_manifest.json (P7) + test_impact_map.json (P8)
# so the frontend HelperManifest page can fetch both in one API call.
#
# The page is dev-time knowledge only — no runtime impact, no DB writes.
# Manifests are auto-generated at MCP startup (see main.py lifespan) and
# written to repo root. This endpoint reads them from disk (not regenerated
# on every call — that would re-scan every .py.tpl file, too slow).
#
# P9-C refactor: the response builder lives in
# ``src.mcp_server.manifest.api.build_helper_manifest_response`` so the same
# logic can be served from BOTH FastAPI (port 8000) and Starlette (port 8002,
# via the ``_register_helper_manifest_route`` route in main.py). This file
# is a thin FastAPI wrapper.
#
# Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P9 (L558-674)
@app.get("/api/helper-manifest", response_model=Dict[str, Any])
async def helper_manifest():
    """Return merged helper manifest + test impact map for visualization.

    See :func:`src.mcp_server.manifest.api.build_helper_manifest_response`
    for the response shape and error semantics.
    """
    from src.mcp_server.manifest.api import build_helper_manifest_response
    return build_helper_manifest_response()

# # 数据模型
# class Book(BaseModel):
#     id: int
#     title: str
#     author: str

# # 示例数据
# books_db = [
#     Book(id=1, title="Python入门", author="张三"),
#     Book(id=2, title="FastAPI开发", author="李四")
# ]

# # 执行python代码
# @app.get("/api/books", response_model=List[Book])
# async def get_books():
#     return books_db

# # 关闭浏览器
# @app.get("/api/books/{book_id}", response_model=Book)
# async def get_book(book_id: int):
#     for book in books_db:
#         if book.id == book_id:
#             return book
#     raise HTTPException(status_code=404, detail="Book not found")

# # 添加新书籍
# @app.post("/api/books", response_model=Book, status_code=201)
# async def add_book(book: Book):
#     books_db.append(book)
#     return book
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
# 开发运行命令：uvicorn src.fast-api.playwright_api:app --reload
# 生产运行命令: uvicorn src.fast-api.playwright_api:app --host 0.0.0.0 --port 8000 --workers 4
