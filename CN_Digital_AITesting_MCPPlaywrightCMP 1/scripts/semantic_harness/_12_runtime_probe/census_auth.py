"""Census authentication seam (IoC auth dispatch) — spec migrate-census-probe-async.

Provides the SINGLE dispatch point for census login:
  - CensusAuthProvider Protocol: ONE async method ``ensure_authenticated(
    page, context) -> AuthOutcome``. No ABC hierarchy, no plugin registry
    (spec "架构决策记录" — minimal interface).
  - LegacyAuthProvider: default for ALL projects. Preserves the legacy
    three-branch login BEHAVIOR (adapter storage_state injection at context
    build → saved storage_state.json reuse → env form fill / SSO round-trip),
    not the sync implementation.
  - AdapterLoginProvider: explicit opt-in (``census_auth_mode: adapter_login``)
    for external-SUT projects without session-restore capability — logs in
    IN-CONTEXT via ``harness_login.login_page`` (same chain as case execution
    and precheck: LoginRouter → project strategy, DB credentials, OTP
    auto-fetched inside the strategy).
  - resolve_provider: explicit config dispatch, conservative fallback to
    legacy on config load failure / missing field / UNRECOGNIZED value. An
    invalid value logs a WARNING naming the value — silent fallback would
    make the operator believe adapter login is active when it is not (spec
    Scenario "Config load failure or invalid value is conservative").

Consumed by ``census_probe.run_census`` (Task 4 wiring). The page-touching
legacy login helpers themselves stay in census_probe — they are coupled to
its import-guard reload semantics (see test_census_probe
``_install_fake_playwright``) — and are invoked lazily from here so a
reloaded census_probe module is always what the seam calls.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Protocol

logger = logging.getLogger(__name__)

# Same import-guard pattern as census_probe: this module must stay importable
# in environments without Playwright (the census then skips with a WARNING).
try:
    from playwright.async_api import Error as PlaywrightError
except ImportError:  # pragma: no cover - environment without Playwright
    PlaywrightError = Exception  # type: ignore[assignment,misc]


# ── Auth outcome (maps onto the existing skip semantics) ────────────────────

AUTH_STATUS_LOGGED_IN = "logged_in"
AUTH_STATUS_ALREADY_AUTHENTICATED = "already_authenticated"
AUTH_STATUS_FAILED = "failed"

# skip_reason written when a provider reports failure (spec Requirement
# "Auth outcome feeds existing skip semantics" —沿用 skipped/skip_reason
# 产物机制, the enum value is auth_failed).
AUTH_FAILED_SKIP_REASON = "auth_failed"


@dataclass(frozen=True)
class AuthOutcome:
    """Result of a provider's authentication attempt.

    status is one of logged_in / already_authenticated / failed; reason
    carries the failure detail for logs (not written to artifacts).
    """

    status: str
    reason: str = ""

    @property
    def ok(self) -> bool:
        """True when the census may proceed with page enumeration."""
        return self.status in (AUTH_STATUS_LOGGED_IN, AUTH_STATUS_ALREADY_AUTHENTICATED)


def census_skip_reason(outcome: AuthOutcome) -> str:
    """Map an AuthOutcome onto the census skip_reason semantics.

    failed → "auth_failed" (artifacts still written via _empty_inventory,
    pipeline never interrupted); success states → "" (not skipped).
    """
    if outcome.status == AUTH_STATUS_FAILED:
        return AUTH_FAILED_SKIP_REASON
    return ""


# ── Provider seam (single-method Protocol) ──────────────────────────────────

class CensusAuthProvider(Protocol):
    """Minimal census auth seam — ONE async method, nothing more."""

    async def ensure_authenticated(self, page: Any, context: Any) -> AuthOutcome:
        """Ensure the census page/context carries an authenticated session."""
        ...


# ── Legacy provider (default — behavior zero change) ────────────────────────

class LegacyAuthProvider:
    """Legacy three-branch census login — default for every project.

    Branch semantics + hit order preserved verbatim from census_probe:
      1. Adapter storage_state injection (context build):
         ``harness_login.login_storage_state_sync(project)`` wins when it
         returns a state (DB credentials → executor login strategy →
         storage_state captured in a private-thread browser).
      2. Saved storage_state.json reuse (context build): the file written by
         a previous successful census login.
      3. env form fill / SSO round-trip (``census_probe._login``):
         already-authenticated detection → SSO click → classic
         username/password form flow.

    The page-touching helpers stay in census_probe (single implementation,
    lazy import preserves its fake-playwright reload test semantics) and
    become async with the Task 3 migration. What is preserved here is the
    legacy BEHAVIOR, not the sync implementation.
    """

    def __init__(self, project: str, project_id: int = 0):
        self.project = project
        self.project_id = project_id
        # Per-run context, bound via configure() by the run_census call site.
        self.base_url: str = ""
        self.static_probe_results: Dict[str, Any] = {}
        self.output_dir: Optional[Path] = None

    def configure(
        self,
        base_url: str = "",
        static_probe_results: Optional[Dict[str, Any]] = None,
        output_dir: Optional[Path] = None,
    ) -> None:
        """Bind the per-run values the legacy branches need."""
        if base_url:
            self.base_url = base_url
        if static_probe_results is not None:
            self.static_probe_results = static_probe_results
        if output_dir is not None:
            self.output_dir = output_dir

    def context_storage_state(self) -> Optional[Any]:
        """Storage-state injection for ``browser.new_context`` (branches 1+2).

        Returns the adapter storage_state dict, the saved storage_state.json
        path, or None. Log messages mirror census_probe's originals so the
        migration log parity is preserved (baseline diff relies on them).
        """
        adapter_state = None
        try:
            from semantic_harness._12_runtime_probe.harness_login import (
                login_storage_state_sync,
            )
            adapter_state = login_storage_state_sync(self.project)
        except Exception as exc:  # noqa: BLE001 — adapter failure falls through
            logger.warning("[Census] login — harness_login adapter failed: %s", exc)
        if adapter_state:
            logger.info(
                "[Census] login — using harness_login adapter session (%d cookies)",
                len(adapter_state.get("cookies", [])),
            )
            return adapter_state
        saved = (Path(self.output_dir) / "storage_state.json") if self.output_dir else None
        if saved is not None and saved.exists():
            logger.info("[Census] reusing saved storage state: %s", saved)
            return str(saved)
        return None

    async def ensure_authenticated(self, page: Any, context: Any) -> AuthOutcome:
        """Run the legacy login flow on the census page (branch 3)."""
        from semantic_harness._12_runtime_probe import census_probe as cp

        login_ok = await cp._login(page, self.base_url, self.static_probe_results)
        if not login_ok:
            return AuthOutcome(status=AUTH_STATUS_FAILED, reason="login_failed")
        if self.output_dir:
            storage_state_path = Path(self.output_dir) / "storage_state.json"
            try:
                await context.storage_state(path=str(storage_state_path))
                logger.info(
                    "[Census] login — storage state saved to %s", storage_state_path,
                )
            except PlaywrightError as exc:
                logger.warning("[Census] login — storage state save failed: %s", exc)
        return AuthOutcome(status=AUTH_STATUS_LOGGED_IN)


# ── Adapter provider (explicit opt-in — external SUT, in-context login) ─────

class AdapterLoginProvider:
    """In-context adapter login for external-SUT projects (explicit opt-in).

    Calls ``harness_login.login_page`` ON the census page/context — the SAME
    login chain as case execution and precheck (LoginRouter → project
    strategy, DB credentials, OTP auto-fetched inside the strategy). This
    eliminates the storage_state relay for SUTs that cannot restore a
    session from storage_state (flow_tms evidence: three-round session
    probe — cookie/sessionStorage injection renders the same login page).
    """

    def __init__(self, project: str, project_id: int = 0):
        self.project = project
        self.project_id = project_id

    def configure(
        self,
        base_url: str = "",
        static_probe_results: Optional[Dict[str, Any]] = None,
        output_dir: Optional[Path] = None,
    ) -> None:
        """No-op — adapter login derives everything from the project config."""

    def context_storage_state(self) -> None:
        """No injection — the in-context login owns authentication."""
        return None

    async def ensure_authenticated(self, page: Any, context: Any) -> AuthOutcome:
        """Log in on the census page via the harness login adapter."""
        from semantic_harness._12_runtime_probe import harness_login

        try:
            ok = await harness_login.login_page(page, self.project, self.project_id)
        except Exception as exc:  # noqa: BLE001 — mapped to a skip, never fatal
            logger.warning("[Census] login — adapter in-context login failed: %s", exc)
            return AuthOutcome(
                status=AUTH_STATUS_FAILED, reason=f"adapter_login_error: {exc}",
            )
        if ok:
            return AuthOutcome(status=AUTH_STATUS_LOGGED_IN)
        return AuthOutcome(status=AUTH_STATUS_FAILED, reason="adapter_login_failed")


# ── Dispatch (explicit config, conservative fallback) ───────────────────────

def resolve_provider(project: str, project_id: int = 0) -> CensusAuthProvider:
    """Dispatch the census auth provider by explicit config (no heuristics).

    Conservative fallback (spec Scenario "Config load failure or invalid
    value is conservative"): config load failure / missing field / invalid
    value ALL select LegacyAuthProvider. An invalid value additionally logs
    a WARNING naming the value — falling back silently would make the
    operator believe adapter login is active when it is not.
    """
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        config = ProjectConfig.load(project)
    except Exception as exc:  # noqa: BLE001 — conservative default
        logger.info(
            "[CensusAuth] config load failed for %s (%s) — legacy provider "
            "(conservative default)",
            project, exc,
        )
        return LegacyAuthProvider(project, project_id)
    project_id = project_id or int(getattr(config, "project_id", 0) or 0)
    mode = str(getattr(config, "census_auth_mode", "") or "").strip()
    if mode == "adapter_login":
        return AdapterLoginProvider(project, project_id)
    if mode and mode != "legacy":
        logger.warning(
            "[CensusAuth] unrecognized census_auth_mode value '%s' for project "
            "%s — falling back to legacy",
            mode, project,
        )
    return LegacyAuthProvider(project, project_id)
