"""Account write-permission matrix schema — Phase P0 (project-agnostic).

Knowledge object backing the "can the TEST ACCOUNT write on this page?"
gate: for every page of a project it records the observed write capability
plus the probe evidence that backs the claim. States per page
(``MatrixState``):

  - unknown             — never probed; consumers must fall back to the
                          legacy read-only page list (never waive writable)
  - probed_writable     — a write probe succeeded and the row persisted
  - probed_readonly_403 — a write probe got HTTP 403 (read-only RBAC)
  - probed_write_noop   — the write "succeeded" at UI level but the record
                          is never persisted (product defect / silent loss)
  - guarded_ui_noaccess — the deployed app renders a client-side guard
                          screen ("No access to …") INSTEAD of the page UI
                          for the test account: no table, no inputs. Write
                          probes are moot here; the correct case shape is a
                          guard-assert (navigate → verify guard message)
  - drift_suspected     — a later observation contradicts the recorded
                          state; the matrix cell may be stale

Validation contract (enforced at construction by pydantic plus the
``_validate_cells`` model validator):

  - every non-unknown cell MUST carry ``Evidence`` (a repo-relative artifact
    path + an ISO 8601 timestamp, optional notes)
  - ``capability`` must be one of the five ``MatrixState`` values
  - page names must be unique within a matrix
  - evidence timestamps must parse as ISO 8601

This schema knows NOTHING about specific projects: the project identity
lives only in the ``project`` field of the data file. Seed data files live
in ``data/<project_slug>.json`` (see loader.py).
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


class MatrixState(str, Enum):
    """Write-capability state of one page for the test account.

    Six states per page (guarded_ui_noaccess added 2026-09-14 after the
    client-side guard hardening was probed live).
    """

    UNKNOWN = "unknown"
    PROBED_WRITABLE = "probed_writable"
    PROBED_READONLY_403 = "probed_readonly_403"
    PROBED_WRITE_NOOP = "probed_write_noop"
    GUARDED_UI_NOACCESS = "guarded_ui_noaccess"
    DRIFT_SUSPECTED = "drift_suspected"


def _require_iso_timestamp(field: str, value: str) -> None:
    """Raise ValueError unless ``value`` is a parseable ISO 8601 timestamp."""
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field} must be a non-empty ISO 8601 timestamp")
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"{field} is not a valid ISO 8601 timestamp: {value!r}"
        ) from exc


class Evidence(BaseModel):
    """Pointer to the probe artifact that backs one capability cell."""

    artifact: str = Field(min_length=1)
    timestamp: str = Field(min_length=1)
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _check(self) -> "Evidence":
        if not self.artifact.strip():
            raise ValueError("evidence.artifact must be a non-empty relative path")
        if Path(self.artifact).is_absolute():
            raise ValueError(
                "evidence.artifact must be a repo-relative path, "
                f"got absolute path: {self.artifact!r}"
            )
        _require_iso_timestamp("evidence.timestamp", self.timestamp)
        return self


class PageCapability(BaseModel):
    """One matrix cell: a page and the test account's write capability on it.

    Note: the "non-unknown requires evidence" invariant is enforced at the
    matrix level (``PermissionMatrix._validate_cells``) because it is a
    cross-cell contract of the whole file, not of a single cell.
    """

    page: str = Field(min_length=1)
    capability: MatrixState
    evidence: Optional[Evidence] = None

    @model_validator(mode="after")
    def _check(self) -> "PageCapability":
        if not self.page.strip():
            raise ValueError("page must be a non-empty page name")
        return self


class RoleCapability(BaseModel):
    """One v2 cell: a role's write capability on a page.

    Same five-state machine and evidence contract as ``PageCapability``,
    but keyed by (role, page) instead of page alone. ``role`` must match
    the environment's AgentAccountSecret role domain — enforcement lives at
    the consumer (loader ``find_min_privileged_role`` receives
    ``allowed_roles`` injected by the caller), NOT here: this schema stays
    project- and DB-agnostic.
    """

    role: str = Field(min_length=1)
    page: str = Field(min_length=1)
    capability: MatrixState
    evidence: Optional[Evidence] = None
    pending_confirmation: bool = False

    @model_validator(mode="after")
    def _check(self) -> "RoleCapability":
        if not self.role.strip():
            raise ValueError("role must be a non-empty role name")
        if not self.page.strip():
            raise ValueError("page must be a non-empty page name")
        return self


class NeedsRoleEvidenceEntry(BaseModel):
    """A write action whose page has no probed_writable role yet.

    Written idempotently by the gate's wall-only branch (same page+action
    updates ``last_seen`` only); removed when forensics backfills the
    corresponding ``role_capabilities`` cell. Single source of truth inside
    the matrix seed file — never a separate JSON file.
    """

    page: str = Field(min_length=1)
    action: Optional[str] = None
    reason: str = Field(min_length=1)
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None

    @model_validator(mode="after")
    def _check(self) -> "NeedsRoleEvidenceEntry":
        if not self.page.strip():
            raise ValueError("page must be a non-empty page name")
        if not self.reason.strip():
            raise ValueError("reason must be a non-empty string")
        for field_name in ("first_seen", "last_seen"):
            value = getattr(self, field_name)
            if value:
                _require_iso_timestamp(f"{field_name}", value)
        return self


class PermissionMatrix(BaseModel):
    """Whole-project write-permission matrix (one seed JSON file)."""

    project: str = Field(min_length=1)
    version: str = Field(min_length=1)
    generated_at: str = Field(min_length=1)
    pages: List[PageCapability] = Field(default_factory=list)
    accounts: Dict[str, str] = Field(default_factory=dict)
    # v2 sections — optional so v1-only seed files load unchanged.
    role_capabilities: List[RoleCapability] = Field(default_factory=list)
    needs_role_evidence: List[NeedsRoleEvidenceEntry] = Field(default_factory=list)
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _validate_cells(self) -> "PermissionMatrix":
        seen = set()
        for cell in self.pages:
            if cell.page in seen:
                raise ValueError(f"duplicate page entry: {cell.page!r}")
            seen.add(cell.page)
            if cell.capability != MatrixState.UNKNOWN and cell.evidence is None:
                raise ValueError(
                    f"page {cell.page!r} has capability "
                    f"{cell.capability.value!r} without evidence — every "
                    "non-unknown cell requires evidence (artifact + timestamp)"
                )
        seen_pairs = set()
        for cell in self.role_capabilities:
            key = (cell.role, cell.page)
            if key in seen_pairs:
                raise ValueError(
                    f"duplicate role capability cell: role={cell.role!r} "
                    f"page={cell.page!r}"
                )
            seen_pairs.add(key)
            if cell.capability != MatrixState.UNKNOWN and cell.evidence is None:
                raise ValueError(
                    f"role {cell.role!r} page {cell.page!r} has capability "
                    f"{cell.capability.value!r} without evidence — every "
                    "non-unknown cell requires evidence (artifact + timestamp)"
                )
        return self


def validate_matrix(data: Any) -> PermissionMatrix:
    """Parse and validate raw matrix data (e.g. a parsed JSON dict).

    Raises ``pydantic.ValidationError`` on any schema violation: invalid
    state value, non-unknown cell without evidence, duplicate page, empty
    names, or an unparseable evidence timestamp.
    """
    return PermissionMatrix.model_validate(data)
