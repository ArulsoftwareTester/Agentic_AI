"""Backend HTTP fetch helpers for the P8 test impact map.

This module isolates all HTTP I/O (queries to the C# backend on port 5001)
from the manifest generation logic. Each function returns a list of dict
records on success or [] on failure (non-fatal — map is still written with
metadata flagging the source as ``empty_or_failed``).

Why a separate module:
  - The manifest generators (P7 helper_manifest, P8 test_impact_map) should
    not be coupled to HTTP transport details.
  - Tests can mock any fetcher independently via
    ``patch.multiple('src.mcp_server.manifest.backends', ...)``.
  - Future data sources (e.g. direct EF Core queries via a C# → Python
    bridge) can be added here without touching manifest generators.

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P8 (L478-557)
"""
from __future__ import annotations

import logging
from typing import List

logger = logging.getLogger(__name__)


# HTTP timeout for backend API calls. Long enough for /TestCase/GetTestCasePageList
# (which may return thousands of records) but short enough to not block startup
# for too long if the backend is unhealthy.
_HTTP_TIMEOUT_SECONDS = 8.0


def get_backend_base_url() -> str:
    """Return the backend base URL (port 5001) for P8 DB queries.

    Reuses AppConfig.UPLOAD_SERVER_URL (same as capability_learned_writer.py)
    so a single config drives all backend HTTP traffic. Falls back to
    ``http://localhost:5001`` if AppConfig is unavailable (very unlikely at
    MCP startup time, but defensive coding keeps startup robust).
    """
    try:
        from src.config.app_config import AppConfig
        return AppConfig.UPLOAD_SERVER_URL.rstrip("/")
    except Exception:
        return "http://localhost:5001"


def fetch_capability_learned_list() -> List[dict]:
    """Fetch all CapabilityLearned records (for four_tuple extraction).

    GET {base_url}/api/capabilitylearned/list

    Returns:
        list of CapabilityLearnedEntity dicts (Project/Context/Action/
        TargetType/IntentHintJson/...). Returns [] on failure (non-fatal —
        map will be partial but still written, with metadata flagging the
        source as ``empty_or_failed``).
    """
    try:
        import httpx
        url = f"{get_backend_base_url()}/api/capabilitylearned/list"
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("Tag") == 1:
                    return data.get("Data") or []
        logger.warning(
            f"P8: capabilitylearned/list returned status={resp.status_code}, "
            f"Tag={data.get('Tag') if 'data' in locals() else 'unknown'}"
        )
        return []
    except Exception as e:
        logger.warning(f"P8: failed to fetch capabilitylearned list (non-fatal): {e}")
        return []


def fetch_project_list() -> List[dict]:
    """Fetch all ProjectEntity records (for ProjectName ↔ ProjectId mapping).

    GET {base_url}/Project/Get

    Returns:
        list of ProjectEntity dicts (Id/Name/Description/...). Returns []
        on failure.
    """
    try:
        import httpx
        url = f"{get_backend_base_url()}/Project/Get"
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("Tag") == 1:
                    return data.get("Data") or []
        logger.warning(
            f"P8: Project/Get returned status={resp.status_code}, "
            f"Tag={data.get('Tag') if 'data' in locals() else 'unknown'}"
        )
        return []
    except Exception as e:
        logger.warning(f"P8: failed to fetch project list (non-fatal): {e}")
        return []


def fetch_testcase_list() -> List[dict]:
    """Fetch all TestCaseEntity records (for ProjectId → case_ids mapping).

    POST {base_url}/TestCase/GetTestCasePageList with large PageSize.
    Returns TestCaseModel dicts (containing LongId / TestId / ProjectId).
    Returns [] on failure.

    TestCaseModel is the controller's response shape (not the raw entity),
    but it contains the fields P8 needs: LongId (= TestCaseEntity.Id) and
    ProjectId. We use TestId as the case_id (more human-readable than LongId).
    """
    try:
        import httpx
        url = f"{get_backend_base_url()}/TestCase/GetTestCasePageList"
        # PageSize=999999 to pull everything in one request. The endpoint
        # accepts TestCaseListParam (Pagination-derived) — empty filters +
        # huge page size = all records.
        payload = {"PageSize": 999999, "PageIndex": 1}
        with httpx.Client(timeout=_HTTP_TIMEOUT_SECONDS * 2) as client:
            resp = client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("Tag") == 1:
                    return data.get("Data") or []
        logger.warning(
            f"P8: TestCase/GetTestCasePageList returned status={resp.status_code}, "
            f"Tag={data.get('Tag') if 'data' in locals() else 'unknown'}"
        )
        return []
    except Exception as e:
        logger.warning(f"P8: failed to fetch testcase list (non-fatal): {e}")
        return []
