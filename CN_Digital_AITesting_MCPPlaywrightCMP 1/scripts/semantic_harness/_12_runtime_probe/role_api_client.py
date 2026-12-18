"""Role-handle API client for the permission-wall dual-track disposal.

Spec: role-permission-handling-and-case-dualization Task 4. This module
ISOLATES every HTTP contract detail of the C# backend's role-handling
endpoints (``TestCaseController``, YiSha.Admin.WebApi) behind one class so
the recovery orchestrator (``_90_pipeline/role_recovery.py``) stays
contract-agnostic. Subclasses :class:`~semantic_harness._12_runtime_probe.
drift_api_client.DriftApiClient` — transport (auth headers, Tag==1 envelope,
error mapping) and ``get_project_test_cases`` are inherited unchanged.

Endpoints (route template ``[Route("[controller]/[action]")]`` — URLs are
``{base}/TestCase/{Action}`` with NO ``/api`` prefix):

  - POST /TestCase/UpdateRoleHandleStatus
        request  { ProjectId: long, CaseIds: [long],
                   Status: "role_wall" | "role_privileged" | "needs_human",
                   Detail: str|null (evidence / "confirmed" / "wall_broken"),
                   RoleId: str|null (backfill — EMPTY case RoleIds ONLY) }
        response { Tag, Data: { Updated, RoleIdBackfilled, RoleIdSkipped } }
        RoleId safety contract (C# RoleHandleRequest.cs): the requested
        RoleId is validated against the AgentAccountSecret role domain of
        the project's environments and only FILLS EMPTY RoleIds — manual
        values are never overwritten (RoleIdSkipped counts the protected).
  - POST /TestCase/ConfirmRoleHandle
        request  { CaseId: long, EnvironmentId: long, SuiteId: long }
        response { Tag, Data: { Updated, Enqueued, BatchRunId } }
        (UI medium-confidence one-click confirm; sets Detail='confirmed'
        and enqueues via the batch mechanism when EnvironmentId > 0)
  - GET  /TestCase/GetRoleHandleSummary?projectId=<id>
        response { Tag, Data: { Wall, Privileged, NeedsHuman, WallBroken,
                                LastHandledAt } }
        (WallBroken counts cases whose RoleHandleDetail contains
        'wall_broken' — the 权限墙失效 alarm)
  - POST /TestCase/EnqueueAllForProject
        request  { ProjectId: str, EnvironmentId: str, SuiteId: str,
                   TestCaseIds: [str] (empty/absent = ALL project cases) }
        response { Tag, Data: BatchEnqueueResult { BatchRunId,
                   TotalEnqueued, TotalFailed, ... } }

Usage::

    from semantic_harness._12_runtime_probe.role_api_client import RoleApiClient

    client = RoleApiClient()
    client.update_role_handle_status(
        project_id=1013446403617202176, case_ids=[123],
        status="role_wall", detail='{"required_role": "Admin"}', role_id="Admin",
    )
    summary = client.get_role_handle_summary(1013446403617202176)
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

from semantic_harness._12_runtime_probe.drift_api_client import (
    DriftApiClient,
    _pick,
)

logger = logging.getLogger(__name__)

ENDPOINT_UPDATE_STATUS = "/TestCase/UpdateRoleHandleStatus"
ENDPOINT_CONFIRM = "/TestCase/ConfirmRoleHandle"
ENDPOINT_SUMMARY = "/TestCase/GetRoleHandleSummary"
ENDPOINT_ENQUEUE_ALL = "/TestCase/EnqueueAllForProject"

# Closed set mirrored from UpdateRoleHandleStatusRequest.Status (C#).
STATUS_ROLE_WALL = "role_wall"
STATUS_ROLE_PRIVILEGED = "role_privileged"
STATUS_NEEDS_HUMAN = "needs_human"


class RoleApiClient(DriftApiClient):
    """Client over the role-handling backend endpoints (drift transport)."""

    # ── POST /TestCase/UpdateRoleHandleStatus ────────────────────────────

    def update_role_handle_status(
        self,
        project_id: int,
        case_ids: Sequence[int],
        status: str,
        detail: str = "",
        role_id: str = "",
    ) -> Dict[str, Any]:
        """Bulk-stamp the per-case role-handling marker (+ RoleId backfill).

        Returns ``{"updated", "role_id_backfilled", "role_id_skipped"}``.
        ``role_id=""`` skips the backfill entirely (status/detail only).
        """
        if status not in (STATUS_ROLE_WALL, STATUS_ROLE_PRIVILEGED,
                          STATUS_NEEDS_HUMAN):
            raise ValueError(
                f"illegal RoleHandleStatus '{status}' — closed set: "
                f"{STATUS_ROLE_WALL} | {STATUS_ROLE_PRIVILEGED} | "
                f"{STATUS_NEEDS_HUMAN}",
            )
        ids = [int(c) for c in (case_ids or []) if int(c) > 0]
        if not ids:
            return {"updated": 0, "role_id_backfilled": 0, "role_id_skipped": 0}
        body: Dict[str, Any] = {
            "ProjectId": int(project_id),
            "CaseIds": ids,
            "Status": status,
            "Detail": str(detail or ""),
        }
        if role_id:
            body["RoleId"] = str(role_id)
        payload = self._request("POST", ENDPOINT_UPDATE_STATUS, json_body=body)
        data = _pick(payload, "Data", {}) or {}
        result = {
            "updated": int(_pick(data, "Updated", 0) or 0),
            "role_id_backfilled": int(
                _pick(data, "RoleIdBackfilled", 0) or 0,
            ),
            "role_id_skipped": int(_pick(data, "RoleIdSkipped", 0) or 0),
        }
        logger.info(
            "[RoleApiClient] UpdateRoleHandleStatus status=%s cases=%d → "
            "updated=%d backfilled=%d skipped=%d",
            status, len(ids), result["updated"],
            result["role_id_backfilled"], result["role_id_skipped"],
        )
        return result

    # ── POST /TestCase/ConfirmRoleHandle ─────────────────────────────────

    def confirm_role_handle(
        self,
        case_id: int,
        environment_id: int,
        suite_id: int = 0,
    ) -> Dict[str, Any]:
        """One-click confirm a medium-confidence privileged clone.

        Sets RoleHandleDetail='confirmed' and enqueues the case when
        ``environment_id`` > 0. Returns
        ``{"updated", "enqueued", "batch_run_id"}``.
        """
        body = {
            "CaseId": int(case_id),
            "EnvironmentId": int(environment_id),
            "SuiteId": int(suite_id),
        }
        payload = self._request("POST", ENDPOINT_CONFIRM, json_body=body)
        data = _pick(payload, "Data", {}) or {}
        result = {
            "updated": int(_pick(data, "Updated", 0) or 0),
            "enqueued": bool(_pick(data, "Enqueued", False)),
            "batch_run_id": str(_pick(data, "BatchRunId", "") or ""),
        }
        logger.info(
            "[RoleApiClient] ConfirmRoleHandle case=%d → updated=%d "
            "enqueued=%s batch=%s",
            case_id, result["updated"], result["enqueued"],
            result["batch_run_id"],
        )
        return result

    # ── GET /TestCase/GetRoleHandleSummary ───────────────────────────────

    def get_role_handle_summary(self, project_id: int) -> Dict[str, Any]:
        """Library Role Handling stat block (wall/privileged/needs_human/
        wall_broken counts + last handled timestamp)."""
        payload = self._request(
            "GET", ENDPOINT_SUMMARY, params={"projectId": int(project_id)},
        )
        data = _pick(payload, "Data", {}) or {}
        return {
            "wall": int(_pick(data, "Wall", 0) or 0),
            "privileged": int(_pick(data, "Privileged", 0) or 0),
            "needs_human": int(_pick(data, "NeedsHuman", 0) or 0),
            "wall_broken": int(_pick(data, "WallBroken", 0) or 0),
            "last_handled_at": _pick(data, "LastHandledAt", None),
        }

    # ── POST /TestCase/EnqueueAllForProject ──────────────────────────────

    def enqueue_cases(
        self,
        project_id: int,
        environment_id: int,
        case_ids: Sequence[int],
        suite_id: int = 0,
    ) -> Dict[str, Any]:
        """Enqueue specific case ids via the batch enqueue endpoint.

        Returns ``{"batch_run_id", "requested", "enqueued", "failed"}``.
        """
        ids = [str(int(c)) for c in (case_ids or []) if int(c) > 0]
        if not ids:
            return {"batch_run_id": "", "requested": 0, "enqueued": 0,
                    "failed": 0}
        body = {
            "ProjectId": str(int(project_id)),
            "EnvironmentId": str(int(environment_id)),
            "SuiteId": str(int(suite_id)),
            "TestCaseIds": ids,
        }
        payload = self._request("POST", ENDPOINT_ENQUEUE_ALL, json_body=body)
        data = _pick(payload, "Data", {}) or {}
        result = {
            "batch_run_id": str(_pick(data, "BatchRunId", "") or ""),
            "requested": len(ids),
            "enqueued": int(_pick(data, "TotalEnqueued", 0) or 0),
            "failed": int(_pick(data, "TotalFailed", 0) or 0),
        }
        logger.info(
            "[RoleApiClient] EnqueueAllForProject cases=%d → enqueued=%d "
            "failed=%d batch=%s",
            result["requested"], result["enqueued"], result["failed"],
            result["batch_run_id"],
        )
        return result


def build_role_handle_detail(
    required_role: str,
    confidence: str,
    evidence: Optional[List[Dict[str, Any]]] = None,
    reason: str = "",
) -> str:
    """Compact JSON stored in RoleHandleDetail — the 文件:行 evidence trail
    the Library tooltip / Home Role Handling tab render."""
    import json

    compact = [
        {"file": e.get("file", ""), "line": e.get("line", 0),
         "kind": e.get("kind", "")}
        for e in (evidence or []) if isinstance(e, dict)
    ]
    return json.dumps(
        {"required_role": required_role, "confidence": confidence,
         "evidence": compact[:6], "reason": reason},
        ensure_ascii=False,
    )
