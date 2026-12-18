"""Thin HTTP client for the UI-drift auto-detection backend endpoints.

Spec: ui-drift-auto-detection (Task 4). This module ISOLATES every HTTP
contract detail (endpoint URLs, request/response shapes, auth header) of the
C# backend's "UI Drift Auto-Detection" region
(``TestCaseController``, YiSha.Admin.WebApi) behind a small class so the
drift detector stays contract-agnostic and the endpoints are trivially
adjustable in one place.

Endpoints (all on TestCaseController — route template
``[Route("[controller]/[action]")]``, so URLs are ``{base}/TestCase/{Action}``
with NO ``/api`` prefix; verified against the harness's existing
``GetTestCasePageList`` calls in run_pipeline.py):

  - POST /TestCase/ImportDomCensusSnapshot
        request ImportDomCensusSnapshotRequest:
          { ProjectId: long, BatchId: str, ProbeTime: DateTime,
            BaselineVersion: str (optional — version-aware backend),
            Items: [{ PageName, Url, ElementLabel, ElementType, Visible,
                      Enabled, Count, InModal, BaselineVersion }] }
        response { Tag, Data: { Imported: int } }
  - GET  /TestCase/GetDomCensusBatches?projectId=<id>&top=<n>
        response { Tag, Data: [{ BatchId, ProbeTime, ItemCount,
                                 BaselineVersion }] }
        (ordered by ProbeTime desc — Data[0] is the LATEST batch;
        BaselineVersion is "" on backends predating the versioned-baseline
        migration)
  - POST /TestCase/GetDomCensusSnapshotList
        request DomCensusSnapshotListParam:
          { ProjectId: long, BatchId: str, PageIndex, PageSize }
        response { Tag, Data: [DomCensusSnapshotEntity rows], Total: int }
  - POST /TestCase/SaveUiDriftReport
        request SaveUiDriftReportRequest:
          { ProjectId: long, BatchIdPrev: str, BatchIdLatest: str,
            Items: [{ PageName, ElementLabel, ChangeType, Detail }] }
        response { Tag, Data: { Saved: int } }
        (ChangeType closed set: Added | Removed | Changed; empty Items are
        rejected by the backend — callers must skip the call)
  - POST /TestCase/UpdateUiDriftStatus
        request UpdateUiDriftStatusRequest:
          { Updates: [{ TestCaseId: long, UiDriftStatus: str,
                        UiDriftDetail: str,
                        DriftBaselineVersion: str (optional) }] }
        response { Tag, Data: { Updated: int } }
        (UiDriftStatus closed set: changed | unchanged | not_checked on the
        version-aware backend — legacy clean | drifted | not_checked; empty
        Updates are rejected by the backend — callers must skip the call)
  - POST /TestCase/GetTestCasePageList
        request TestCaseListParam (subset): { ProjectId, PageIndex, PageSize }
        response { Tag, Data: [TestCaseModel rows] } — used to fetch the
        project's test cases (Id/LongId, TestName, Module, TestCaseDetail,
        TestStepComplete) for drift matching.

Version master (master-data revision, spec: versioned-baseline-drift-triage):
census rows / case verdicts store the STABLE VersionCode proxy key; the
human-facing DisplayName lives in DriftVersionMasterEntity so renaming the
formal version name is a ONE-ROW edit with whole-chain effect.

  - POST /TestCase/ResolveDriftVersionMaster
        request { ProjectId: long, RawVersion: str (may be empty),
                  Source: str (optional closed-set override pkg|manual|seed) }
        response { Tag, Data: DriftVersionMasterModel }
        (return-or-create: non-empty RawVersion matches by DisplayName then
        VersionCode, creates with the next auto VersionCode when missing;
        empty RawVersion resolves/creates the project's draft row)
  - POST /TestCase/SaveDriftVersionMaster
        request { Id, ProjectId, DisplayName, Confirmed (bool?), Remark }
        (create Id=0 / update Id>0 — VersionCode is allocated server-side
        and immutable)
  - GET  /TestCase/GetDriftVersionMasterList?projectId=<id>
        response { Tag, Data: [DriftVersionMasterModel] }

Response envelope: every endpoint returns ``{ Tag, Data, ... }`` with
``Tag == 1`` on success (the platform's TData convention — same check as
batch_standardizer's login handler and run_pipeline's write-backs).

Auth: reuses ``batch_standardizer._get_backend_auth_headers`` — Bearer
ApiToken acquired via POST /User/Login with HARNESS_LOGIN_USER /
HARNESS_LOGIN_PASSWORD (token cached per api_base). When credentials are
absent the calls proceed unauthenticated (empty header dict).

Base URL resolution (same order as artifact_persister):
  explicit ``api_base`` argument → HARNESS_API_BASE_URL env var →
  AppConfig.UPLOAD_SERVER_URL → http://localhost:5001.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:  # pragma: no cover — requests is a harness dependency
    REQUESTS_AVAILABLE = False
    requests = None  # type: ignore[assignment]

# Default backend base URL (same fallback as artifact_persister).
DEFAULT_API_BASE = "http://localhost:5001"

# ── Endpoint constants (adjust here if the backend routes change) ───────────

ENDPOINT_IMPORT_SNAPSHOT = "/TestCase/ImportDomCensusSnapshot"
ENDPOINT_GET_BATCHES = "/TestCase/GetDomCensusBatches"
ENDPOINT_GET_SNAPSHOT_LIST = "/TestCase/GetDomCensusSnapshotList"
ENDPOINT_SAVE_DRIFT_REPORT = "/TestCase/SaveUiDriftReport"
ENDPOINT_UPDATE_DRIFT_STATUS = "/TestCase/UpdateUiDriftStatus"
# Existing endpoint reused for fetching the project's test cases.
ENDPOINT_GET_CASE_PAGE_LIST = "/TestCase/GetTestCasePageList"
# Version master (master-data revision): stable VersionCode allocation /
# formal-name one-row rename / project master list.
ENDPOINT_RESOLVE_VERSION_MASTER = "/TestCase/ResolveDriftVersionMaster"
ENDPOINT_SAVE_VERSION_MASTER = "/TestCase/SaveDriftVersionMaster"
ENDPOINT_GET_VERSION_MASTER_LIST = "/TestCase/GetDriftVersionMasterList"


class DriftApiError(RuntimeError):
    """Raised when a drift API call fails (non-200, Tag != 1, or transport)."""


def resolve_api_base(api_base: Optional[str] = None) -> str:
    """Resolve the backend base URL (explicit → env → AppConfig → default)."""
    if api_base:
        return api_base.rstrip("/")
    url = os.environ.get("HARNESS_API_BASE_URL", "")
    if url:
        return url.rstrip("/")
    try:
        from src.config.app_config import AppConfig
        return AppConfig.UPLOAD_SERVER_URL.rstrip("/")
    except Exception:
        return DEFAULT_API_BASE


def _pick(payload: Any, key_pascal: str, default: Any = None) -> Any:
    """Read a response field tolerating PascalCase/camelCase (the backend's
    JsonResult serializer has used both depending on configuration)."""
    if not isinstance(payload, dict):
        return default
    if key_pascal in payload:
        return payload[key_pascal]
    camel = key_pascal[0].lower() + key_pascal[1:]
    return payload.get(camel, default)


class DriftApiClient:
    """Thin client over the UI-drift backend endpoints (see module docstring
    for the exact request/response contracts)."""

    def __init__(
        self,
        api_base: Optional[str] = None,
        timeout: float = 60.0,
        page_size: int = 500,
    ):
        self.api_base = resolve_api_base(api_base)
        self.timeout = timeout
        # Server-side page size for the paged list endpoints.
        self.page_size = page_size
        self._headers: Optional[Dict[str, str]] = None

    # ── Transport ───────────────────────────────────────────────────────

    def _auth_headers(self) -> Dict[str, str]:
        """Bearer-token headers (cached; empty dict when unauthenticated)."""
        if self._headers is None:
            try:
                from semantic_harness._65_dryrun.batch_standardizer import (
                    _get_backend_auth_headers,
                )
                self._headers = _get_backend_auth_headers(self.api_base)
            except Exception as exc:  # noqa: BLE001 — auth is best-effort
                logger.warning(
                    "[DriftApiClient] auth header acquisition failed "
                    "(proceeding unauthenticated): %s", exc,
                )
                self._headers = {}
        return self._headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Issue one request and return the parsed JSON payload.

        Raises :class:`DriftApiError` on transport errors, non-200 status,
        or ``Tag != 1`` (the platform's success marker).
        """
        if not REQUESTS_AVAILABLE:
            raise DriftApiError("requests library not installed")
        url = f"{self.api_base.rstrip('/')}{path}"
        try:
            resp = requests.request(
                method, url,
                params=params, json=json_body,
                headers=self._auth_headers(), timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise DriftApiError(f"{method} {url} failed: {exc}") from exc
        if resp.status_code != 200:
            raise DriftApiError(
                f"{method} {url} returned HTTP {resp.status_code}: "
                f"{resp.text[:200]}"
            )
        try:
            payload = resp.json()
        except ValueError as exc:
            raise DriftApiError(f"{method} {url} returned non-JSON body") from exc
        tag = _pick(payload, "Tag")
        if tag != 1:
            message = _pick(payload, "Message", "")
            raise DriftApiError(
                f"{method} {url} returned Tag={tag}: {message}"
            )
        return payload

    # ── Census snapshot endpoints ───────────────────────────────────────

    def import_dom_census_snapshot(
        self,
        project_id: int,
        batch_id: str,
        probe_time: str,
        items: List[Dict[str, Any]],
        baseline_version: str = "",
    ) -> int:
        """POST ImportDomCensusSnapshot — persist one census batch.

        ``baseline_version`` is stamped BOTH at batch level (request body)
        and per item (the caller puts ``BaselineVersion`` on each item) so
        the version reaches the DB rows regardless of which shape the
        backend's request model binds — an old backend without the column
        simply ignores the extra fields.

        Returns the number of rows imported.
        """
        if not items:
            raise DriftApiError("ImportDomCensusSnapshot requires non-empty items")
        body = {
            "ProjectId": int(project_id),
            "BatchId": str(batch_id),
            "ProbeTime": probe_time,
            "Items": items,
        }
        if baseline_version:
            body["BaselineVersion"] = str(baseline_version)
        payload = self._request("POST", ENDPOINT_IMPORT_SNAPSHOT, json_body=body)
        data = _pick(payload, "Data", {}) or {}
        return int(_pick(data, "Imported", 0) or 0)

    def get_dom_census_batches(self, project_id: int, top: int = 2) -> List[Dict[str, Any]]:
        """GET GetDomCensusBatches — latest batches, newest first.

        Returns a list of ``{"BatchId": str, "ProbeTime": str,
        "ItemCount": int, "BaselineVersion": str, "VersionCode": str,
        "VersionName": str}`` dicts (field casing normalized;
        ``BaselineVersion`` is "" on backends predating the versioned-baseline
        migration; VersionCode/VersionName are "" on backends predating the
        version-master revision).
        """
        payload = self._request(
            "GET", ENDPOINT_GET_BATCHES,
            params={"projectId": int(project_id), "top": int(top)},
        )
        data = _pick(payload, "Data", [])
        if not isinstance(data, list):
            raise DriftApiError("GetDomCensusBatches returned a non-list Data")
        return [
            {
                "BatchId": str(_pick(b, "BatchId", "") or ""),
                "ProbeTime": str(_pick(b, "ProbeTime", "") or ""),
                "ItemCount": int(_pick(b, "ItemCount", 0) or 0),
                "BaselineVersion": str(_pick(b, "BaselineVersion", "") or ""),
                "VersionCode": str(_pick(b, "VersionCode", "") or ""),
                "VersionName": str(_pick(b, "VersionName", "") or ""),
            }
            for b in data if isinstance(b, dict)
        ]

    def get_dom_census_snapshot_rows(
        self, project_id: int, batch_id: str,
    ) -> List[Dict[str, Any]]:
        """POST GetDomCensusSnapshotList — ALL snapshot rows of one batch.

        Pages through the backend's pagination (PageSize = ``self.page_size``)
        until every row is fetched. Returns the raw row dicts with normalized
        PascalCase keys (PageName/ElementLabel/ElementType/Visible/Enabled/
        Count/InModal).
        """
        rows: List[Dict[str, Any]] = []
        page_index = 1
        while True:
            body = {
                "ProjectId": int(project_id),
                "BatchId": str(batch_id),
                "PageIndex": page_index,
                "PageSize": self.page_size,
            }
            payload = self._request(
                "POST", ENDPOINT_GET_SNAPSHOT_LIST, json_body=body,
            )
            data = _pick(payload, "Data", [])
            if not isinstance(data, list):
                raise DriftApiError(
                    "GetDomCensusSnapshotList returned a non-list Data"
                )
            rows.extend(item for item in data if isinstance(item, dict))
            total = int(_pick(payload, "Total", len(rows)) or 0)
            if len(data) < self.page_size or len(rows) >= total:
                break
            page_index += 1
        return rows

    # ── Drift report + case status endpoints ────────────────────────────

    def save_ui_drift_report(
        self,
        project_id: int,
        batch_id_prev: str,
        batch_id_latest: str,
        items: List[Dict[str, Any]],
    ) -> int:
        """POST SaveUiDriftReport — persist the diff between two batches.

        Returns the number of report rows saved.
        """
        if not items:
            raise DriftApiError("SaveUiDriftReport requires non-empty items")
        body = {
            "ProjectId": int(project_id),
            "BatchIdPrev": str(batch_id_prev),
            "BatchIdLatest": str(batch_id_latest),
            "Items": items,
        }
        payload = self._request("POST", ENDPOINT_SAVE_DRIFT_REPORT, json_body=body)
        data = _pick(payload, "Data", {}) or {}
        return int(_pick(data, "Saved", 0) or 0)

    def update_ui_drift_status(
        self, updates: List[Dict[str, Any]], version: str = "",
    ) -> int:
        """POST UpdateUiDriftStatus — bulk-write per-case drift verdicts.

        ``updates`` items: ``{"TestCaseId": int, "UiDriftStatus": str,
        "UiDriftDetail": str}`` (status closed set: changed / unchanged /
        not_checked on the version-aware backend; legacy backends accepted
        clean / drifted / not_checked). When ``version`` is non-empty every
        update is additionally stamped with ``DriftBaselineVersion`` (the
        version the verdict was computed against — mirrors the new
        TestCaseEntity column; Task 2.1 writes both fields in one batch).

        Returns the number of cases updated.
        """
        if not updates:
            raise DriftApiError("UpdateUiDriftStatus requires non-empty updates")
        if version:
            updates = [
                {**u, "DriftBaselineVersion": str(version)} for u in updates
            ]
        body = {"Updates": updates}
        payload = self._request("POST", ENDPOINT_UPDATE_DRIFT_STATUS, json_body=body)
        data = _pick(payload, "Data", {}) or {}
        return int(_pick(data, "Updated", 0) or 0)

    # ── Version master (master-data revision) ────────────────────────────

    def resolve_drift_version_master(
        self, project_id: int, raw_version: str = "", source: str = "",
    ) -> Dict[str, Any]:
        """POST ResolveDriftVersionMaster — return-or-create a master row.

        ``raw_version`` non-empty → match by DisplayName then VersionCode,
        create (next auto VersionCode, DisplayName = raw_version) when
        missing. Empty → the project's draft row (Source="manual", empty
        DisplayName), created when missing — the "version not known yet"
        placeholder that still yields a stable VersionCode for stamping.

        ``source`` optionally overrides the CREATED row's origin (closed set
        pkg | manual | seed — the one-shot seed script passes "seed");
        existing rows are returned unchanged regardless.

        Returns the normalized master dict
        ``{"Id", "ProjectId", "VersionCode", "DisplayName", "Confirmed",
        "Source", "Remark"}``.
        """
        body: Dict[str, Any] = {
            "ProjectId": int(project_id),
            "RawVersion": str(raw_version or ""),
        }
        if source:
            body["Source"] = str(source)
        payload = self._request(
            "POST", ENDPOINT_RESOLVE_VERSION_MASTER, json_body=body,
        )
        data = _pick(payload, "Data", {}) or {}
        if not isinstance(data, dict):
            raise DriftApiError(
                "ResolveDriftVersionMaster returned a non-dict Data"
            )
        return self._normalize_master(data)

    def save_drift_version_master(
        self,
        master_id: int = 0,
        project_id: int = 0,
        display_name: str = "",
        confirmed: Optional[bool] = None,
        remark: str = "",
    ) -> Dict[str, Any]:
        """POST SaveDriftVersionMaster — create (Id=0) or update (Id>0).

        Only DisplayName / Confirmed / Remark are editable — VersionCode is
        allocated server-side and immutable (renaming the formal version name
        is THIS one-row edit; census rows keep their stable proxy key).
        Returns the normalized master dict (see resolve_drift_version_master).
        """
        body: Dict[str, Any] = {
            "Id": int(master_id),
            "ProjectId": int(project_id),
            "DisplayName": str(display_name or ""),
            "Remark": str(remark or ""),
        }
        if confirmed is not None:
            body["Confirmed"] = bool(confirmed)
        payload = self._request(
            "POST", ENDPOINT_SAVE_VERSION_MASTER, json_body=body,
        )
        data = _pick(payload, "Data", {}) or {}
        if not isinstance(data, dict):
            raise DriftApiError("SaveDriftVersionMaster returned a non-dict Data")
        return self._normalize_master(data)

    def get_drift_version_master_list(self, project_id: int) -> List[Dict[str, Any]]:
        """GET GetDriftVersionMasterList — every master row of a project.

        Returns normalized master dicts (see resolve_drift_version_master),
        oldest first.
        """
        payload = self._request(
            "GET", ENDPOINT_GET_VERSION_MASTER_LIST,
            params={"projectId": int(project_id)},
        )
        data = _pick(payload, "Data", [])
        if not isinstance(data, list):
            raise DriftApiError(
                "GetDriftVersionMasterList returned a non-list Data"
            )
        return [self._normalize_master(m) for m in data if isinstance(m, dict)]

    @staticmethod
    def _normalize_master(data: Dict[str, Any]) -> Dict[str, Any]:
        """PascalCase/camelCase-tolerant normalization of a master row."""
        return {
            "Id": int(_pick(data, "Id", 0) or 0),
            "ProjectId": int(_pick(data, "ProjectId", 0) or 0),
            "VersionCode": str(_pick(data, "VersionCode", "") or "").strip(),
            "DisplayName": str(_pick(data, "DisplayName", "") or "").strip(),
            "Confirmed": bool(_pick(data, "Confirmed", False) or False),
            "Source": str(_pick(data, "Source", "") or "").strip(),
            "Remark": str(_pick(data, "Remark", "") or ""),
        }

    # ── Test case fetch (existing endpoint, reused for case matching) ───

    def get_project_test_cases(self, project_id: int) -> List[Dict[str, Any]]:
        """POST GetTestCasePageList — every non-deleted test case of a project.

        Pages through the backend's pagination. Returns TestCaseModel row
        dicts with normalized keys: Id, TestName, Module, TestCaseDetail,
        TestStepComplete, UiDriftStatus, UiDriftDetail (the drift columns
        are needed so chain checks can read back MARK verdicts).
        """
        cases: List[Dict[str, Any]] = []
        page_index = 1
        while True:
            body = {
                "ProjectId": str(project_id),
                "PageIndex": page_index,
                "PageSize": self.page_size,
            }
            payload = self._request(
                "POST", ENDPOINT_GET_CASE_PAGE_LIST, json_body=body,
            )
            data = _pick(payload, "Data", [])
            if not isinstance(data, list):
                raise DriftApiError("GetTestCasePageList returned a non-list Data")
            for item in data:
                if not isinstance(item, dict):
                    continue
                cases.append({
                    "Id": _pick(item, "Id", ""),
                    "TestName": str(_pick(item, "TestName", "") or ""),
                    "Module": str(_pick(item, "Module", "") or ""),
                    "TestCaseDetail": str(_pick(item, "TestCaseDetail", "") or ""),
                    "TestStepComplete": str(_pick(item, "TestStepComplete", "") or ""),
                    "UiDriftStatus": str(_pick(item, "UiDriftStatus", "") or ""),
                    "UiDriftDetail": str(_pick(item, "UiDriftDetail", "") or ""),
                })
            if len(data) < self.page_size:
                break
            page_index += 1
        return cases
