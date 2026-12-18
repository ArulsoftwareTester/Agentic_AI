"""Runtime Executability Precheck (P1 — harness-runtime-executability-precheck).

Stage 7.5 in the 8-stage pipeline model. Runs AFTER convergence_audit (inside
the ``validation`` stage) and BEFORE case_importer (inside the
``import_postprocess`` stage).

For each generated case, the precheck:
  1. Reuses ONE headless chromium session across all cases (fast — no per-case
     browser startup). On browser crash mid-case, restarts the browser and
     marks the current case as ``precheck_result = "skipped"`` (environment
     issue, not case issue).
  2. ``page.goto(case.start_url)`` (wait_until="domcontentloaded" — SPAs
     keep background sockets open forever, networkidle never settles;
     P-Fix-PrecheckSpaGoto 2026-09-02).
  3. Executes steps 1..N (default N=4 from :data:`PRECHECK_DEPTH`) via the
     existing ``template_base.ExecutorBase.build()`` executor (DO NOT
     reimplement step execution — the executor is the source of truth for
     step semantics). When a case has fewer than N steps, runs to the last
     step (no error — not a failure).
  4. After each step, captures a side-effect snapshot (URL, modal_open,
     tab_active, dom_delta) using
     :class:`src.playwright_server.side_effect_detector.SideEffectDetector`.
  5. Before step N+1, the next step's sample_code is built and executed. If
     the sample_code raises a Playwright ``TimeoutError`` (target element not
     found on the current page state) → ``precheck_result = "failed"`` with
     reason ``target_unreachable_from_prior_step_state``. If the sample_code
     raises any other exception → ``precheck_result = "failed"`` with reason
     ``step_execution_error: <error>``.
  6. On all-first-N-steps-success → ``precheck_result = "passed"``.

Per-case timeout: 60s (hard-coded for V1 per spec "Open Questions" point 2).
On browser session crash mid-case → restart browser, mark current case as
``precheck_result = "skipped"`` (different from failed — environment issue,
not case issue).

Results are written to ``notes/{project}/harness/precheck_results.json``.
The case_importer reads this file and stamps ``precheck_result`` on each
imported TestCaseEntity row; cases with ``"failed"`` are imported with
``RunStatus = Blocked`` (TestCaseRunStatus.Blocked = 6) so they don't
pollute batch-run pass-rate metrics.

Usage (from the pipeline):
    precheck = RuntimeExecutabilityPrecheck(project="testing_coworker")
    results = await precheck.run(cases)

The module is designed for testability: ``_build_step_sample_code``,
``_execute_step``, ``_capture_side_effect``, and ``_launch_browser`` are
overridable hooks so unit tests can inject mocks without launching a real
browser. See ``tests/adhoc/test_p1_runtime_executability_precheck.py``.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import random
import re
import sys
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add scripts/ to sys.path so ``import semantic_harness...`` works whether the
# module is run as part of the pipeline or imported directly by tests.
# File location: <repo>/scripts/semantic_harness/_80_precheck/runtime_executability_precheck.py
#   parents[0] = _80_precheck
#   parents[1] = semantic_harness
#   parents[2] = scripts   <- need this on sys.path
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

# Also add the CMP repo root (parents[3]) so ``import src.mcp_server...``
# works — build_sample_code / page_executor live in src/, and running the
# pipeline from scripts/ leaves repo root off sys.path (evidence: 2026-09-01
# dealforce precheck — 149/149 cases failed with "ModuleNotFoundError: No
# module named 'src'" at build_sample_code).
_REPO_ROOT = _SCRIPTS_DIR.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

logger = logging.getLogger(__name__)

# Canonical not_run reason enum (spec: repair-cases-only-pipeline-drop-gates —
# "not_run 原因枚举统一"). Imported from the freshness audit — the single
# source; NEVER redefine it here. Precheck not_run rows carry one of:
#   artifact_missing  — a settled source-driven artifact is absent/unusable
#   registry_drift    — identity not covered by registry/census/nav inventory
#                       (or registry-vs-census drift above the precheck gate)
#   census_stale      — advisory routing signal from ontology_audit
#   auth_unavailable  — login smoke failed (whole-stage degradation)
from semantic_harness._35_audit.ontology_freshness_audit import (  # noqa: E402
    NOT_RUN_REASONS,
    _census_is_usable,
    _iter_registry_elements,
    census_confirmed_keys,
    compute_freshness,
)


# ── Constants ────────────────────────────────────────────────────────────────

#: Default precheck depth — number of steps to execute per case (spec
#: "Resolved Questions" point 1: N=4 covers P1 Create Entity = navigate +
#: click Add + fill Name + fill Description + click Save).
PRECHECK_DEPTH = 4

#: Per-case hard timeout in seconds (spec "Open Questions" point 2: 60s
#: covers 4 steps × ~10s each + overhead, hard-coded for V1).
PER_CASE_TIMEOUT_SEC = 60

#: Valid precheck_result values.
_VALID_RESULTS = ("not_run", "passed", "failed", "skipped")

#: Reason string for target-not-on-page failures.
_REASON_TARGET_UNREACHABLE = "target_unreachable_from_prior_step_state"

# ── Registry-only path + freshness gates (spec:
#    repair-cases-only-pipeline-drop-gates — Requirement
#    "precheck 探测基于可信元素源", Tasks 3.1–3.4) ─────────────────────────────

#: Settled source-driven artifacts (the ONLY resolution sources for
#: navigation/element identities — no parallel guessed-label path exists).
#: All live under notes/<project>/harness/.
REGISTRY_FILENAME = "element_registry.json"
CENSUS_FILENAME = "runtime_dom_inventory.json"
NAV_MENU_FILENAME = "nav_menu_inventory.json"
FRESHNESS_REPORT_FILENAME = "ontology_freshness_report.json"

#: Precheck drift gate: when element_registry vs runtime census mismatch
#: (drift_rate) exceeds 20%, affected cases degrade to not_run(registry_drift)
#: instead of being probed/failed. (Spec scenario: "注册表失配时探测降级";
#: stricter than the ontology_audit 10% fail-fast gate — here the gate only
#: routes to not_run, it never fails the stage.)
PRECHECK_DRIFT_THRESHOLD = 0.20

# not_run reason constants (values of the canonical NOT_RUN_REASONS enum).
REASON_ARTIFACT_MISSING = "artifact_missing"
REASON_CENSUS_STALE = "census_stale"
REASON_REGISTRY_DRIFT = "registry_drift"
REASON_AUTH_UNAVAILABLE = "auth_unavailable"


# ── Browser-launch + executor hooks (overridable for testing) ───────────────


async def _default_launch_browser():
    """Launch a headless chromium browser via Playwright.

    Returns ``(browser, playwright)`` — caller is responsible for closing both.

    Raises:
        ImportError: if Playwright is not installed.
        Exception: if browser launch fails (caller treats as "skipped").
    """
    from playwright.async_api import async_playwright  # type: ignore

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=True)
    return browser, pw


# ── Login support (mirrors census_probe._login) ─────────────────────────────
# P1-Precheck-Login: the precheck navigates to dashboard_url which requires
# authentication. Without login, ALL cases fail at page.goto because the
# frontend redirects to /login. Login once after browser launch, save
# storage_state (cookies + localStorage), and reuse for all case contexts.

_LOGIN_USERNAME_SELECTORS = [
    "input[name=userName]",
    "input[name=username]",
    "input[name=email]",
    "input[type=email]",
    "input[placeholder*=Account]",
    "input[placeholder*=User]",
    # P-Fix-PrecheckLoginSelectors (breakpoint #11, 2026-09-21): the Flow TMS
    # login page (https://flow-qa.centific.com/lds/login, antd LoginForm)
    # renders input#normal_login_username with an EMPTY name attribute and
    # placeholder="Email Address" — none of the selectors above matched, so
    # every precheck session failed login ("no username field matched") and
    # 244/309 cases failed at step 1 with "Menu item not found" (unauthenticated
    # redirect to /login). Add id/placeholder-based fallbacks that match the
    # antd LoginForm conventions (id suffix "username", placeholder "Email").
    'input[placeholder*="Email" i]',
    'input[id*="username" i]',
    'input[id*="user" i]',
]
_LOGIN_PASSWORD_SELECTOR = "input[type=password]"
_LOGIN_SUBMIT_SELECTORS = [
    "button[type=submit]",
    "button:has-text(\"Login\")",
    "button:has-text(\"Sign in\")",
    "button:has-text(\"登录\")",
    "input[type=submit]",
]
_LOGIN_REDIRECT_WAIT_SEC = 10
# P-Fix-PrecheckLoginSelectors (breakpoint #11): remote SPA login pages may
# hydrate their form after domcontentloaded — scan the selector list this
# many times (1s apart) before giving up.
_LOGIN_FORM_SCAN_ATTEMPTS = 5


def _load_saved_sso_state(project: str) -> Optional[Dict[str, Any]]:
    """Load a saved SSO session (storage_state.json) for SSO-only projects.

    DealForce and other trust-proxy SSO apps have no username/password login
    form (only an SSO redirect), so ``_default_login``'s credentials path can
    never authenticate them. The census probe persists the operator's manual
    SSO sign-in to ``notes/<project>/harness/storage_state.json`` (see
    save_sso_session.py) — reuse it here so the precheck runs authenticated.

    Returns the storage_state dict (cookies + origins) when the file exists
    and contains cookies, else None.
    """
    import json
    try:
        state_path = (
            Path(__file__).resolve().parent.parent.parent.parent
            / "notes" / project / "harness" / "storage_state.json"
        )
        if not state_path.exists():
            return None
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(state, dict) and state.get("cookies"):
            logger.info(
                "[Precheck] login — reusing saved SSO session: %s", state_path
            )
            return state
    except Exception as e:
        logger.warning("[Precheck] login — failed to load saved SSO state: %s", e)
    return None


async def _default_login(browser: Any, project: str) -> Optional[Dict[str, Any]]:
    """Log in to the app and return Playwright storage_state for reuse.

    Resolution order:
      1. Saved SSO session — ``notes/<project>/harness/storage_state.json``
         (written by save_sso_session.py). Used by SSO-only projects
         (e.g. dealforce) that have no credential login form.
      2. Credentials login — create a temporary context, navigate to the
         project's login_url, fill credentials from HARNESS_LOGIN_USER /
         HARNESS_LOGIN_PASS env vars, click submit, wait for redirect away
         from /login, then extract ``context.storage_state()``.

    Mirrors census_probe._login (L501-L611) but uses async Playwright API.

    Args:
        browser: Playwright Browser instance.
        project: Project name (for config lookup).

    Returns:
        storage_state dict (cookies + origins) on success, None on failure
        (missing credentials, login form not found, redirect timeout).
    """
    # P-Precheck-SSOState: SSO-only projects authenticate via the saved
    # storage_state.json (same file the census probe reuses automatically).
    saved_state = _load_saved_sso_state(project)
    if saved_state:
        return saved_state

    # Harness login adapter (root-cause fix 2026-09-22): run the SAME login
    # the executor runs — DB credentials (Environment + AgentAccountSecret,
    # same selection semantics as AgentAccountSecretService) + the project's
    # login strategy from src/playwright_server/login. HARNESS_LOGIN_* env
    # vars below remain the fallback when the adapter finds no DB
    # credentials or the strategy login fails.
    try:
        from semantic_harness._12_runtime_probe.harness_login import (
            login_storage_state,
        )
        adapter_state = await login_storage_state(project)
        if adapter_state:
            logger.info(
                "[Precheck] login — harness_login adapter session acquired "
                "(%d cookies)", len(adapter_state.get("cookies", [])),
            )
            return adapter_state
    except Exception as e:
        logger.warning("[Precheck] login — harness_login adapter failed: %s", e)

    user = os.environ.get("HARNESS_LOGIN_USER", "").strip()
    # Primary: HARNESS_LOGIN_PASSWORD (consistent with census_probe + batch_standardizer).
    # Legacy fallback: HARNESS_LOGIN_PASS (short form, for backward compat).
    password = os.environ.get("HARNESS_LOGIN_PASSWORD", "").strip()
    if not password:
        password = os.environ.get("HARNESS_LOGIN_PASS", "").strip()
    if not user or not password:
        logger.warning(
            "[Precheck] login — HARNESS_LOGIN_USER/HARNESS_LOGIN_PASSWORD not set; "
            "ALL cases will fail at page.goto (frontend redirects to /login). "
            "Set $env:HARNESS_LOGIN_USER and $env:HARNESS_LOGIN_PASSWORD before "
            "running the pipeline."
        )
        return None

    # Resolve login_url from project config
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        cfg = ProjectConfig.load(project)
        login_url = cfg.login_url or ""
        if not login_url:
            logger.warning("[Precheck] login — no login_url in project config")
            return None
    except Exception as e:
        logger.warning("[Precheck] login — config load failed: %s", e)
        return None

    import time
    context = await browser.new_context()
    page = await context.new_page()
    try:
        logger.info("[Precheck] login — navigating to %s", login_url)
        try:
            await page.goto(login_url, wait_until="domcontentloaded", timeout=15_000)
        except Exception as e:
            logger.warning("[Precheck] login — page.goto failed: %s", e)
            return None

        # Fill username. P-Fix-PrecheckLoginSelectors (breakpoint #11): the
        # SUT login page is a remote SPA (antd) — the form may not be
        # hydrated when domcontentloaded fires, so retry the selector scan
        # a few times before declaring "no username field matched".
        user_filled = False
        for attempt in range(_LOGIN_FORM_SCAN_ATTEMPTS):
            for selector in _LOGIN_USERNAME_SELECTORS:
                try:
                    loc = page.locator(selector).first
                    if await loc.count() > 0:
                        await loc.fill(user, timeout=3_000)
                        try:
                            await loc.blur(timeout=1_000)
                        except Exception:
                            pass
                        user_filled = True
                        logger.debug("[Precheck] login — username filled via %s", selector)
                        break
                except Exception:
                    continue
            if user_filled:
                break
            if attempt < _LOGIN_FORM_SCAN_ATTEMPTS - 1:
                await asyncio.sleep(1)
        if not user_filled:
            logger.warning("[Precheck] login — no username field matched")
            return None

        # Fill password
        try:
            pw_loc = page.locator(_LOGIN_PASSWORD_SELECTOR).first
            if await pw_loc.count() == 0:
                logger.warning("[Precheck] login — no password field found")
                return None
            await pw_loc.fill(password, timeout=3_000)
            try:
                await pw_loc.blur(timeout=1_000)
            except Exception:
                pass
        except Exception as e:
            logger.warning("[Precheck] login — password fill failed: %s", e)
            return None

        # Click submit
        submit_clicked = False
        for selector in _LOGIN_SUBMIT_SELECTORS:
            try:
                loc = page.locator(selector).first
                if await loc.count() > 0:
                    await loc.click(timeout=3_000)
                    submit_clicked = True
                    logger.debug("[Precheck] login — submit clicked via %s", selector)
                    break
            except Exception:
                continue
        if not submit_clicked:
            logger.warning("[Precheck] login — no submit button matched")
            return None

        # Wait for redirect away from /login OR token in localStorage
        deadline = time.time() + _LOGIN_REDIRECT_WAIT_SEC
        while time.time() < deadline:
            current_url = page.url or ""
            if "login" not in current_url.lower():
                logger.info("[Precheck] login — succeeded (redirected to %s)", current_url)
                state = await context.storage_state()
                return state
            try:
                token = await page.evaluate("localStorage.getItem('ai-testing-user-token')")
                if token:
                    logger.info("[Precheck] login — succeeded (token in localStorage, URL=%s)", current_url)
                    state = await context.storage_state()
                    return state
            except Exception:
                pass
            await page.wait_for_timeout(200)
        logger.warning("[Precheck] login — timed out waiting for redirect from /login (URL=%s)", page.url)
        return None
    finally:
        try:
            await context.close()
        except Exception:
            pass


# ── Exec wrapper template (mirrors nl_tools_registry.encode_custom_code) ────
# ExecutorBase.build() returns RAW code (no `async def __exec__():` wrapper).
# At runtime, nl_tools_registry.encode_custom_code() wraps the raw code in
# this template before base64-encoding + storing as TestScript. The precheck
# MUST replicate this wrapping — otherwise exec(raw_code, loc) raises
# SyntaxError 'await' outside function (top-level await in Main execution).
#
# Template mirrors nl_tools_registry.py L133-L146:
_EXEC_WRAPPER_TEMPLATE = """import json
import asyncio
import re
import os
import uuid
from datetime import datetime, timezone, timedelta
from loguru import logger
async def __exec__():
    try:
{customcode_placeholder}
        return json.dumps({"status": "passed"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})
"""


def _wrap_raw_code_in_exec(raw_code: str) -> str:
    """Wrap raw executor code in the `async def __exec__():` template.

    Mirrors nl_tools_registry.encode_custom_code (L128-L182) — normalizes
    indentation, indents 8 spaces for the try block, and substitutes into
    the wrapper template. Without this wrapping, exec(raw_code, loc) raises
    SyntaxError 'await' outside function because the executor's Main
    execution block contains top-level `await` statements.

    Args:
        raw_code: Raw code from ExecutorBase.build() (header + helpers +
            main execution + fallback).

    Returns:
        Wrapped code defining `async def __exec__():` suitable for
        exec(code, loc) + await loc['__exec__']().
    """
    import textwrap
    lines = raw_code.split('\n')
    if lines:
        lines[0] = lines[0].lstrip()
    # Find min indent of non-empty lines (excluding first line)
    min_indent = float('inf')
    for line in lines[1:]:
        if line.strip():
            indent = len(line) - len(line.lstrip())
            min_indent = min(min_indent, indent)
    if min_indent == float('inf') or min_indent < 0:
        min_indent = 0
    # Remove min_indent from remaining lines
    processed_lines = [lines[0]] if lines else []
    for line in lines[1:]:
        if line.strip() and len(line) >= min_indent:
            processed_lines.append(line[min_indent:])
        else:
            processed_lines.append(line)
    normalized_code = '\n'.join(processed_lines)
    # Indent 8 spaces for try block
    indented_code = textwrap.indent(normalized_code, "        ")
    return _EXEC_WRAPPER_TEMPLATE.replace("{customcode_placeholder}", indented_code)


def _resolve_page_executor_class(project: str) -> Any:
    """Resolve a project's page executor class (ExecutorBase subclass).

    The precheck must build step sample_code with the SAME executor the
    runtime orchestrator uses — nl_tools_registry._execute_normal_path routes
    by ``effective_project`` to each project's executor (e.g. dealforce →
    DealforcePageExecutor / context "dealforce_page"). Hardcoding
    TestingCoworkerPageExecutor for every project produced sample_code whose
    helpers (externalized via helper_bundle per project/CONTEXT) did not
    match the executor that generated the action block — e.g. dealforce
    batch precheck failed 159/216 cases at step 1 with
    "name '_navigate_menu' is not defined".

    Unknown/legacy projects (e.g. "default", "") fall back to
    TestingCoworkerPageExecutor — the previous hardcoded behavior.

    Lazy imports keep this module importable in environments without the
    full mcp_server package (unit tests mock the build hook instead).
    """
    from src.mcp_server.projects.centrifuge_pricing.page_executor import (
        CentrifugePageExecutor,
    )
    from src.mcp_server.projects.dealforce.page_executor import (
        DealforcePageExecutor,
    )
    from src.mcp_server.projects.flow.page_executor import FlowPageExecutor
    from src.mcp_server.projects.intune.page_executor import IntunePageExecutor
    from src.mcp_server.projects.oneforma.page_executor import (
        OneFormaPageExecutor,
    )
    from src.mcp_server.projects.testing_coworker.page_executor import (
        TestingCoworkerPageExecutor,
    )
    from src.mcp_server.projects.ups.page_executor import UpsPageExecutor

    mapping = {
        "centrifuge_pricing": CentrifugePageExecutor,
        "dealforce": DealforcePageExecutor,
        "flow": FlowPageExecutor,
        "intune": IntunePageExecutor,
        # wcx shares the intune executor stack (nl_tools_registry routes
        # effective_project in ("intune", "wcx") → intune_* executors).
        "wcx": IntunePageExecutor,
        "oneforma": OneFormaPageExecutor,
        "testing_coworker": TestingCoworkerPageExecutor,
        "ups": UpsPageExecutor,
    }
    # P-Fix-PrecheckProjectKey: normalize the incoming project slug the same
    # way the C# runtime does (NormalizeProjectName) before the executor
    # lookup. The precheck receives the HARNESS project name (e.g.
    # "flow_tms"), but the runtime routes by the normalized MCP key ("flow").
    # Without normalization the lookup missed ("flow_tms" not in mapping) and
    # fell back to TestingCoworkerPageExecutor, whose build() emits 4-arg
    # _navigate_menu(...) calls that hit the shared 1-arg helper def →
    # "TypeError: _navigate_menu() takes 1 positional argument but 4 were
    # given" at step 1 on 257/306 precheck cases (bp9 rerun evidence,
    # 2026-09-21).
    from semantic_harness._00_config.project_config import normalize_project_name
    project_key = normalize_project_name(project)
    return mapping.get(project_key, TestingCoworkerPageExecutor)


def _build_verify_step_code(
    intent_hint: Dict[str, Any],
    step: Dict[str, Any],
    project: str,
    step_variables: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """Build a verify step's sample_code via the universal VerifyEngine.

    S5f-F1 (2026-09-04): mirrors the runtime chain — nl_tools_registry
    routes EVERY ``action == "verify"`` intent to dispatch_verify →
    build_verify_sample_code (verify_dispatch.py), never the project
    page executor. The old precheck built verify steps via the executor's
    verify block, so precheck verdicts diverged from runtime (toast /
    error_message / row_count / value assertions behave differently in
    the two engines — e.g. DictionaryPage P19 toast verifies passed the
    executor block but failed VerifyEngine at runtime).

    Returns None when the VerifyEngine cannot handle the step (unsupported
    assertion type, build error) — the caller falls back to the generic
    page-executor verify block (previous precheck behavior).
    """
    from src.mcp_server.verify_engine.verify_dispatch import (
        build_verify_sample_code,
    )

    # Mirror runtime context defaulting (nl_tools_registry L1542-1557):
    # verify steps with text/error/input-like target types default
    # context=form (element-scoped). normalize_flat_to_nested does NOT
    # set context defaults; normalize_verify_intent defaults missing
    # context to "page" — which mismatches runtime for P19-style
    # error-message verifies.
    try:
        _target = intent_hint.get("target") or {}
        _sem = _target.get("semantic_locator") or {}
        if isinstance(_sem, dict) and not _sem.get("context"):
            _t_type = str(_target.get("type", "")).strip().lower()
            if _t_type in (
                "text", "error", "error_message", "message",
                "validation", "validation_error",
                "input", "textarea", "select", "dropdown",
                "checkbox", "radio", "field", "element",
                "button", "link",
            ):
                intent_hint = {
                    **intent_hint,
                    "target": {
                        **_target,
                        "semantic_locator": {**_sem, "context": "form"},
                    },
                }
    except Exception:
        pass

    expectation = (
        step.get("expected")
        or step.get("expected_result")
        or step.get("expectation")
        or ""
    )
    try:
        raw_code = build_verify_sample_code(
            json.dumps(intent_hint, ensure_ascii=False),
            expectation=str(expectation),
            step_variables=step_variables or {},
        )
    except ValueError as e:
        # Unsupported assertion type → caller falls back to page executor.
        logger.debug("[Precheck] VerifyEngine unsupported assertion: %s", e)
        return None
    except Exception as e:
        logger.warning(
            "[Precheck] VerifyEngine build failed (%s: %s) — falling "
            "back to page-executor verify block",
            type(e).__name__, e,
        )
        return None
    return _wrap_raw_code_in_exec(raw_code)


def _track_step_variable(
    step: Dict[str, Any], step_variables: Dict[str, Any],
) -> None:
    """Record a fill/select step's label→value for later verify steps.

    Mirrors the runtime StepVariables capture (label lowercased, spaces →
    underscores) that verify_dispatch._resolve_label_degenerate_expected
    reads to fix value assertions whose expected degenerated to the field
    label. Without this, a precheck verify step after a fill compares the
    input's runtime value against its own LABEL and always fails — a
    false negative the runtime does not have.
    """
    ih = step.get("intent_hint") or {}
    if not isinstance(ih, dict):
        return
    if (ih.get("action") or "") not in ("fill", "select"):
        return
    try:
        from src.mcp_server.intent_models import normalize_flat_to_nested
        nested = normalize_flat_to_nested(dict(ih))
    except Exception:
        nested = ih
    target = nested.get("target") or {}
    sem = target.get("semantic_locator") or {}
    label = (sem.get("label") or "").strip() if isinstance(sem, dict) else ""
    value = target.get("value")
    if isinstance(value, str):
        value = value.strip()
    if not label or value is None or value == "":
        return
    step_variables[label.lower().replace(" ", "_")] = value


def _default_build_step_sample_code(
    step: Dict[str, Any], project: str,
    step_variables: Optional[Dict[str, Any]] = None,
) -> str:
    """Build sample_code for a step via the existing ExecutorBase.build() chain.

    This is the canonical step-execution path — the same code path used by
    the orchestrator at runtime (with the `async def __exec__():` wrapping
    that nl_tools_registry.encode_custom_code performs before storage).

    S5f-F1: verify steps route through the universal VerifyEngine first
    (mirrors runtime dispatch_verify); the page executor is the fallback
    for unsupported assertion types.

    Args:
        step: Case step dict. Must contain ``intent_hint`` (a dict with
            ``action`` + ``target`` + ``semantic_locator`` etc.) and may
            contain ``action`` (legacy natural-language text).
        project: Project name (e.g. "testing_coworker") — used to load the
            project's executor class.
        step_variables: Optional running label→value map from prior
            fill/select steps (mirrors runtime StepVariables). Used by the
            VerifyEngine path to resolve degenerate value assertions.

    Returns:
        sample_code string (Python source that defines ``async def __exec__()``
        and uses Playwright ``page`` from its enclosing scope).

    Raises:
        ValueError: if the step's ``intent_hint`` is missing/empty or the
            ``action`` field is absent — this is a CASE GENERATION bug, not
            a runtime issue. The precheck should mark the case as failed
            with a clear reason so the case generator can be fixed.
        KeyError: if the action is not in the executor's ACTION_BLOCKS.
        ImportError: if the project's executor module cannot be imported.
    """
    # Lazy import — keeps the module importable in environments without the
    # full mcp_server package (e.g. unit tests that mock this function).
    from src.mcp_server.action_codegen import build_sample_code as _build  # noqa: F401

    # P-Fix-PrecheckExecutorMismatch: resolve the PROJECT's executor — the
    # runtime orchestrator routes by effective_project (nl_tools_registry
    # _execute_normal_path), so the precheck must use the same executor to
    # reproduce runtime behavior. Hardcoded TestingCoworkerPageExecutor
    # produced helper mismatches for other projects (dealforce batch:
    # "name '_navigate_menu' is not defined" on 159/216 cases).
    executor_cls = _resolve_page_executor_class(project)

    # Ensure builders are registered (idempotent — register() is safe to call
    # multiple times; later registrations overwrite earlier ones).
    executor_cls.register()

    intent_hint = step.get("intent_hint") or {}
    if not isinstance(intent_hint, dict):
        intent_hint = {}

    # Pattern 1 fix: when intent_hint is empty/missing the action field, raise
    # a clear error instead of defaulting to "unknown" (which produces a
    # confusing KeyError from ACTION_BLOCKS lookup). This is a case generation
    # issue — the case generator should populate intent_hint for every step.
    if not intent_hint or not intent_hint.get("action"):
        step_action_text = (step.get("action") or "")[:100]
        raise ValueError(
            f"missing_intent_hint_for_step (step.action='{step_action_text}'): "
            f"intent_hint is empty or missing 'action' field. "
            f"This is a case generation bug — the case generator must populate "
            f"intent_hint.action for every step so ExecutorBase.build() can "
            f"route to the correct ACTION_BLOCK."
        )

    # P-Fix-PrecheckFlatIntent: normalize flat intent_hint fields (label /
    # value / context / target_type at root) into the canonical nested
    # StructuredIntent shape. The runtime path (nl_tools_registry →
    # validate_schema_or_get_failure → normalize_flat_to_nested) ALWAYS hands
    # the executor a nested intent; the precheck must do the same or
    # templates read empty target fields — e.g. dealforce cases failed with
    # "Button '' not found" because target.semantic_locator.label was empty
    # while the flat root label carried "+ New Analysis".
    from src.mcp_server.intent_models import normalize_flat_to_nested
    intent_hint = normalize_flat_to_nested(intent_hint)

    # P-Fix-DegenerateHintRederive (2026-09-03): historically generated
    # boundary fill steps carry a degenerate hint {"action": "click"} with
    # NO target — the old derive_intent_hint two-group fill regex missed
    # the "Fill 'label' with boundary value: X" single-quote format and fell
    # to its click default. When a click hint carries no locator at all,
    # re-derive from the step's action text (derive_intent_hint is now
    # fixed) instead of executing a doomed label-less click ("Button ''
    # not found"). Only adopt the re-derived hint when it carries a real
    # locator; otherwise keep the original (conservative).
    def _has_locator(h: dict) -> bool:
        t = h.get("target") or {}
        s = t.get("semantic_locator") or {}
        return bool(
            s.get("label") or s.get("text") or s.get("title")
            or s.get("menu_path") or s.get("url")
        )

    if intent_hint.get("action") == "click" and not _has_locator(intent_hint):
        from semantic_harness._48_action_handlers.helpers.step_builder import (
            derive_intent_hint,
        )
        rederived = derive_intent_hint(step.get("action") or "")
        if isinstance(rederived, dict):
            # normalize FIRST: derive emits target-level flat labels which
            # _has_locator only sees after promotion to semantic_locator.
            rederived = normalize_flat_to_nested(rederived)
            if _has_locator(rederived):
                intent_hint = rederived

    # Inject project so ExecutorBase.build can resolve semantic_snapshot.
    intent_hint = {**intent_hint, "project": project}
    action = intent_hint["action"]

    # S5f-F1 (2026-09-04): verify steps route through the universal
    # VerifyEngine — mirrors runtime nl_tools_registry L1910 (parsed.action
    # == "verify" → dispatch_verify, NEVER the project page executor).
    # Fallback: unsupported assertion types / build failures degrade to
    # the generic page-executor verify block below.
    if action == "verify":
        _verify_code = _build_verify_step_code(
            intent_hint, step, project,
            step_variables=step_variables,
        )
        if _verify_code is not None:
            return _verify_code
        logger.info(
            "[Precheck] VerifyEngine unavailable for verify step "
            "(action text: %.120s) — falling back to page-executor "
            "verify block",
            step.get("action") or "",
        )

    # Use the project executor's build() directly — returns RAW code (no
    # `async def __exec__():` wrapper). The wrapper is added by
    # nl_tools_registry.encode_custom_code at storage time; we replicate it
    # here so exec(code, loc) defines __exec__ in loc.
    intent_json = json.dumps(intent_hint, ensure_ascii=False)
    raw_code = executor_cls.build(action, intent_json)
    return _wrap_raw_code_in_exec(raw_code)


def _parse_step_return_status(ret: Any) -> Tuple[Optional[str], str]:
    """Parse a step's return value for an embedded JSON status field.

    Executor templates return a JSON string such as
    ``{"status": "failed", "error": "..."}`` instead of raising. Returns
    ``(status, error)`` where status is the parsed "status" field (None if
    the return value carries no recognizable JSON status — treat as
    success, preserving the legacy behavior for non-JSON returns).
    """
    if ret is None:
        return None, ""
    if isinstance(ret, (bytes, bytearray)):
        ret = ret.decode("utf-8", "replace")
    if not isinstance(ret, str):
        return None, ""
    text = ret.strip()
    if not text.startswith("{"):
        return None, ""
    try:
        obj = json.loads(text)
    except Exception:
        return None, ""
    if not isinstance(obj, dict):
        return None, ""
    status = obj.get("status")
    if not isinstance(status, str) or not status:
        return None, ""
    if status != "passed":
        error = obj.get("error") or obj.get("message") or status
        return status, f"step returned status='{status}': {str(error)[:200]}"
    return status, ""


# P-Fix-PrecheckTransientRetry (2026-09-05): Playwright locator-wait timeouts
# whose failing operation is an IDEMPOTENT setter are retry-safe — re-running
# a fill/select overwrites the same value. Click is deliberately excluded
# (double-click risk: duplicate rows / double-submit). Evidence: 2026-09-05
# 16:09 dealforce precheck Blocked 11 cases on "Locator.fill: Timeout …
# waiting for locator(...)" while the same inputs accepted fills moments
# later (timing blip, not a broken element).
_RETRYABLE_LOCATOR_OPS = (
    "Locator.fill:",
    "Locator.select_option:",
    "Locator.selectOption:",
    "Locator.set_input_files:",
    "Locator.press:",
    "Locator.check:",
    "Locator.uncheck:",
)


def _is_retryable_locator_op(error_msg: str) -> bool:
    """True when the failing Playwright op is an idempotent setter (retry-safe)."""
    return any(op in error_msg for op in _RETRYABLE_LOCATOR_OPS)


# ── P-RootCauseClassification (2026-09-05) ──────────────────────────────────
# Classify a failed case's precheck_failed_reason into a root-cause bucket:
#   environment — infra/timing issues a case re-run can survive: page.goto
#     timeout, fill timeout whose call log shows the locator RESOLVED to an
#     element (contention / not-editable, not missing), browser crash.
#     These are the failures _retry_environment_failures re-runs once.
#   element — the target is missing/hidden/unexpected on the live page
#     ("Input for '<label>' not found", "Button '…' not found on page",
#     "should be visible but is not", "Text not found", "unexpectedly found").
#   semantic — everything else (filter/text/data mismatches, verify logic).
# Order matters: environment rules MUST be evaluated first — a fill timeout
# whose call log says "locator resolved to <input …>" also mentions
# element-ish text and would otherwise be misread as an element failure.
ROOT_CAUSE_ENVIRONMENT = "environment"
ROOT_CAUSE_ELEMENT = "element"
ROOT_CAUSE_SEMANTIC = "semantic"

# Ordered (pattern, root_cause) rules; pattern is a compiled regex or a
# plain substring. First match wins.
_ROOT_CAUSE_RULES: Tuple[Tuple[Any, str], ...] = (
    # ── Environment (checked first — see note above).
    (re.compile(r"page\.goto failed", re.IGNORECASE),
     ROOT_CAUSE_ENVIRONMENT),
    # Fill timeout whose call log shows the locator RESOLVED → the input
    # exists but is busy/not-editable (contention), not missing.
    (re.compile(r"Locator\.fill:[\s\S]*locator resolved to", re.IGNORECASE),
     ROOT_CAUSE_ENVIRONMENT),
    # Browser crash / launch / restart issues (see _is_browser_crash_error).
    (re.compile(
        r"TargetClosedError|target .*has been closed"
        r"|browser_crash|browser_launch_failed|browser_restart_failed",
        re.IGNORECASE,
    ), ROOT_CAUSE_ENVIRONMENT),
    # ── Element (target missing / visibility / unexpected presence).
    ("not found", ROOT_CAUSE_ELEMENT),
    ("should be visible", ROOT_CAUSE_ELEMENT),
    ("unexpectedly found", ROOT_CAUSE_ELEMENT),
    # ── Everything else → semantic (explicit default in classify_root_cause).
)


def classify_root_cause(failed_reason: str) -> str:
    """Classify a failed precheck reason into a root-cause bucket.

    Pure function (no I/O). Returns ``'environment'`` | ``'element'`` |
    ``'semantic'``. Rules are evaluated in order (see ``_ROOT_CAUSE_RULES``);
    the first match wins and unmatched reasons default to ``'semantic'``.
    """
    if not failed_reason:
        return ROOT_CAUSE_SEMANTIC
    for pattern, cause in _ROOT_CAUSE_RULES:
        if isinstance(pattern, re.Pattern):
            if pattern.search(failed_reason):
                return cause
        elif pattern in failed_reason:
            return cause
    return ROOT_CAUSE_SEMANTIC


# ── Failure category + layered attribution (spec Task 3.4) ──────────────────
# Two dimensions are reported per failed result:
#   failure_category — fine-grained WHAT failed (menu_path / nav_target /
#     element / wait_timeout / verify_config / other), derived from the
#     failure reason text. Replay evidence 2026-09-21 (flow_tms 258 failed):
#     menu-path 200 + nav-target 14 + element 30 + wait-timeout 13 + verify
#     config 1.
#   root_cause — layered attribution (WHO owns the fix): nav-family failures
#     (menu-path / nav-target) AND step-1 failures classify as probe-mismatch
#     (root_cause=nav / nav-target, NOT element — the page never rendered
#     under the unauthenticated chain, so element verdicts from step 1 are
#     not real evidence); step>1 element failures keep root_cause=element.
#     Environment failures keep root_cause=environment FIRST — the bounded
#     retry pass (_retry_environment_failures) keys on it.
FAILURE_CATEGORY_MENU_PATH = "menu_path"
FAILURE_CATEGORY_NAV_TARGET = "nav_target"
FAILURE_CATEGORY_ELEMENT = "element"
FAILURE_CATEGORY_WAIT_TIMEOUT = "wait_timeout"
FAILURE_CATEGORY_VERIFY_CONFIG = "verify_config"
FAILURE_CATEGORY_OTHER = "other"

ROOT_CAUSE_NAV = "nav"
ROOT_CAUSE_NAV_TARGET = "nav-target"

# Ordered (pattern, category) rules; first match wins. menu_path/nav_target
# MUST be tested before element — their messages contain "not found" too.
_FAILURE_CATEGORY_RULES: Tuple[Tuple[Any, str], ...] = (
    (re.compile(r"Menu item .+ not found in path", re.IGNORECASE | re.DOTALL),
     FAILURE_CATEGORY_MENU_PATH),
    (re.compile(r"Navigation target .+ not found", re.IGNORECASE | re.DOTALL),
     FAILURE_CATEGORY_NAV_TARGET),
    (re.compile(r"Wait failed|Locator\.wait_for: Timeout", re.IGNORECASE),
     FAILURE_CATEGORY_WAIT_TIMEOUT),
    (re.compile(r"verify requires non-empty", re.IGNORECASE),
     FAILURE_CATEGORY_VERIFY_CONFIG),
    (re.compile(r"not found|should be visible|unexpectedly found", re.IGNORECASE),
     FAILURE_CATEGORY_ELEMENT),
)


def classify_failure_category(failed_reason: str) -> str:
    """Classify a failed precheck reason into a fine-grained failure category.

    Pure function (no I/O). Returns one of the FAILURE_CATEGORY_* values;
    unmatched reasons default to ``other``.
    """
    if not failed_reason:
        return FAILURE_CATEGORY_OTHER
    for pattern, category in _FAILURE_CATEGORY_RULES:
        if pattern.search(failed_reason):
            return category
    return FAILURE_CATEGORY_OTHER


def classify_attribution(failed_reason: str, step_no: Optional[int] = None) -> str:
    """Layered root-cause attribution for a failed precheck result (Task 3.4).

    Layering order:
      1. environment (unchanged from classify_root_cause — the retry pass
         depends on it; a transient goto/fill timeout is not nav drift).
      2. nav family — menu_path failures → ``nav``; nav-target failures →
         ``nav-target`` (probe-mismatch, never element).
      3. element — step>1 keeps ``element`` (real element evidence after a
         registry-hit probe); step 1 degrades to ``nav`` (probe-mismatch:
         the page never rendered properly, so a step-1 element verdict is
         not real evidence).
      4. wait-timeout — step 1 → ``nav`` (page-load wait on an unrendered
         page); step>1 → ``semantic``.
      5. everything else (verify-config / other) → ``semantic`` — real
         case-content issues, fixable in cases_only.
    """
    if classify_root_cause(failed_reason) == ROOT_CAUSE_ENVIRONMENT:
        return ROOT_CAUSE_ENVIRONMENT
    category = classify_failure_category(failed_reason)
    step = step_no or 0
    if category == FAILURE_CATEGORY_MENU_PATH:
        return ROOT_CAUSE_NAV
    if category == FAILURE_CATEGORY_NAV_TARGET:
        return ROOT_CAUSE_NAV_TARGET
    if category == FAILURE_CATEGORY_ELEMENT:
        return ROOT_CAUSE_ELEMENT if step > 1 else ROOT_CAUSE_NAV
    if category == FAILURE_CATEGORY_WAIT_TIMEOUT:
        return ROOT_CAUSE_NAV if step <= 1 else ROOT_CAUSE_SEMANTIC
    return ROOT_CAUSE_SEMANTIC


# ── Registry-only resolution (spec Task 3.1) ────────────────────────────────

def _read_json(path: Path) -> Optional[Any]:
    """Best-effort JSON read; None when missing/malformed (caller decides)."""
    try:
        if not Path(path).is_file():
            return None
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("[Precheck] failed to read %s: %s", path, exc)
        return None


def _menu_path_leaf(menu_path: str) -> str:
    """Last segment of a menu path ("导航栏->Term Base" → "Term Base").

    Mirrors how the execution layer's navigate helper walks the rendered
    menu: the leaf is the item that must exist in the settled nav sources.
    """
    text = str(menu_path or "").strip()
    if not text:
        return ""
    for sep in ("->", "→", ">"):
        if sep in text:
            text = text.split(sep)[-1]
    return text.strip()


def _extract_step_identity(step: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Extract a step's schema-declared identity fields (Task 3.1).

    The probe must read the SAME schema-declared fields the execution layer
    reads (intent_hint.schema.json: menu_path / text / title — plus the
    semantic_locator label), in both nested (target.semantic_locator) and
    flat (root-level) shapes. Returns None when the step carries no
    resolvable identity — there is nothing to gate, so the step proceeds.

    verify steps are excluded: their text/title carry assertion content
    (expected values), not element identity — the VerifyEngine resolves
    those itself.
    """
    ih = step.get("intent_hint") or {}
    if not isinstance(ih, dict):
        return None
    if str(ih.get("action") or "").strip().lower() == "verify":
        return None
    target = ih.get("target") if isinstance(ih.get("target"), dict) else {}
    sem = (
        target.get("semantic_locator")
        if isinstance(target.get("semantic_locator"), dict) else {}
    )

    def _pick(field: str) -> str:
        for src in (sem, target, ih):
            value = src.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return ""

    context = str(ih.get("context") or "").strip().lower()
    target_type = str(
        (target.get("type") if isinstance(target.get("type"), str) else "")
        or ih.get("target_type") or ""
    ).strip().lower()
    action_l = str(ih.get("action") or "").strip().lower()
    # P-FreeTextDataLookup (2026-09-23): a text-lookup step (click/navigate
    # on target_type='text') searches for DATA, not a structural element —
    # dynamic record names the case itself creates ('TB-1777450610') or
    # row-level text below the coarse census granularity. The executor
    # resolves these by text search at runtime; the registry gate (built for
    # structural locators) must not reject them. fill/select with
    # target_type='text' stay gated — their text is an input-field identity.
    if target_type == "text" and action_l in ("click", "navigate", "verify"):
        return None
    identity = {f: _pick(f) for f in ("menu_path", "label", "text", "title")}
    if not any(identity.values()):
        return None
    # P-MenuContainerLabel (2026-09-23): menu-context steps declare the
    # CONTAINER in label ('导航栏' ×464 / 'navigation bar' ×191 / '页面导航栏'
    # ×38 of 800 menu steps across 504 cases) and the MENU ITEM in value.
    # Element identity for a menu_item is the item name (value), not the
    # container — gating on the container label degraded the whole family to
    # not_run(registry miss). Mirror of the Task 1.3 sampling-review C1
    # refinement (data/container ≠ element identity).
    if context == "menu" or target_type == "menu_item":
        # value carries the item name; label is the container — EXCEPT when
        # value/menu_path are both empty and the label IS the item name
        # (~45 steps declare e.g. label='Term Base' with no value). The
        # executor reads the same priority (menu_path → value → label).
        item = _pick("value") or _pick("menu_path") or _pick("label")
        if item:
            return {"menu_path": item}
    return identity


def load_trusted_sources(harness_dir: Path) -> Dict[str, Any]:
    """Load the settled source-driven artifacts (Task 3.1 registry-only path).

    Reads element_registry.json + runtime_dom_inventory.json +
    nav_menu_inventory.json from ``harness_dir`` and builds the label
    indexes the precheck resolves identities against. Missing artifacts are
    recorded (not fatal) — a resolution against absent sources degrades to
    not_run(artifact_missing) instead of a guessed-label probe.

    Page-level (page, label) joins are intentionally relaxed to LABEL-level
    matching: registry pages carry source-code page keys ("PipelinePage")
    while cases carry display names ("TM Management"), so an exact page join
    would wrongly fail every identity. Label-level membership in the settled
    artifacts is the trusted signal.
    """
    harness_dir = Path(harness_dir) if harness_dir else Path(".")
    trusted: Dict[str, Any] = {
        "registry_present": False,
        "registry_labels": set(),
        "census_present": False,
        "census_labels": set(),
        "nav_present": False,
        "nav_usable": False,
        "nav_labels": set(),
    }
    registry = _read_json(harness_dir / REGISTRY_FILENAME)
    if registry:
        trusted["registry_present"] = True
        trusted["registry_labels"] = {
            str(e.get("label", "")).strip()
            for e in _iter_registry_elements(registry)
            if isinstance(e, dict) and str(e.get("label", "")).strip()
        }
    census = _read_json(harness_dir / CENSUS_FILENAME)
    if census is not None:
        trusted["census_present"] = True
        # Census-confirmed labels only — visible live evidence, not
        # probed-but-absent records. Reuses the freshness audit's own
        # confirmation semantics (single source, incl. live_label healing).
        trusted["census_labels"] = {
            label for (_, label) in census_confirmed_keys(census) if label
        }
        # P-MenuContainerLabel (2026-09-23): the census's discovered nav pages
        # ARE runtime-confirmed menu destinations (flow_tms: 16 pages, drift
        # 0.0) — include them so menu_path identities resolve against the
        # page-name form ('Term Bases') even when the nav artifact is
        # unusable (needs_manual_config sediment).
        for menu_key in ("discovered_nav_menu", "nav_menu"):
            menu = census.get(menu_key)
            if isinstance(menu, dict):
                for page in (menu.get("pages") or []):
                    if isinstance(page, str) and page.strip():
                        trusted["census_labels"].add(page.strip())
        # Deep-enumeration captures (Phase 1, ADR hybrid case-path 2026-09-23):
        # census_probe's read-only DOM sweep stores structural elements the
        # element_registry lacks (search placeholders / table column headers /
        # icon-button aria-labels / select placeholders) on each page record
        # as ``runtime_elements``. Visible captures are live evidence — the
        # same confirmation semantics as confirmed registry elements.
        for page_rec in (census.get("pages") or {}).values():
            if not isinstance(page_rec, dict):
                continue
            for rec in (page_rec.get("runtime_elements") or []):
                if (
                    isinstance(rec, dict)
                    and rec.get("visible") is True
                    and str(rec.get("label") or "").strip()
                ):
                    trusted["census_labels"].add(str(rec["label"]).strip())
        # Dropdown menu triggers ('Users', 'Assets', ...) are live-confirmed
        # menu structure recorded by the census's own sidebar discovery; they
        # were previously skipped as non-page nav chrome, leaving menu_path
        # identities that name a group trigger unresolved (flow_tms 'Users'
        # ×38). Consume them as label evidence.
        nav_menu = census.get("discovered_nav_menu")
        if isinstance(nav_menu, dict):
            for trigger in (nav_menu.get("dropdown_menus") or []):
                if isinstance(trigger, str) and trigger.strip():
                    trusted["census_labels"].add(trigger.strip())
    nav = _read_json(harness_dir / NAV_MENU_FILENAME)
    if nav is not None and isinstance(nav, dict):
        trusted["nav_present"] = True
        labels: set = set()
        for item in (nav.get("menu_items") or []):
            if isinstance(item, dict) and str(item.get("label", "")).strip():
                labels.add(str(item["label"]).strip())
        # needs_manual_config=True → the nav sediment never settled (e.g.
        # flow_tms: empty dropdown_menus + needs_manual_config) — unusable.
        if nav.get("needs_manual_config") is True:
            labels = set()
        trusted["nav_labels"] = labels
        trusted["nav_usable"] = bool(labels)
    return trusted


# P-MenuContainerLabel (2026-09-23): runtime nav page names differ from the
# menu-item names cases declare. Explicit alias map, same source as
# census_coverage_expansion_20260923.md §4 (NOT guessed: recorded from the
# real 16-page census rerun).
# P-Res3-MenuDrift (2026-09-25): 'Document Translation' was RENAMED to
# 'Text Content Localization' in the live sidebar (URL /tms/document
# unchanged; runtime_dom_inventory.json). Alias VALUES must be LIVE labels
# and stay in lockstep with the executor template _nav_alias_map
# (page_template.py.tpl) — enforced by
# tests/test_flow_page_executor_gap.py::test_alias_map_same_source_with_precheck.
_NAV_NAME_ALIASES = {
    "term base": "Term Bases",
    "term bases": "Term Bases",
    "video translation projects": "Video Translation",
    "video translation project": "Video Translation",
    "document translation tasks": "Text Content Localization",
    "document translation task": "Text Content Localization",
    "document translation page": "Text Content Localization",
    "document translation页面": "Text Content Localization",
    "document translation 页面": "Text Content Localization",
    "translation memory": "Translation Memories",
    "translation memories": "Translation Memories",
}


def _nav_leaf_matches(declared: str, known: set) -> bool:
    """Menu-item name coverage: exact, case-insensitive, then the explicit
    alias map (declared 'Term Base' vs census page 'Term Bases', etc.)."""
    d = (declared or "").strip()
    if not d:
        return False
    if d in known:
        return True
    dl = d.lower()
    if dl in {k.lower() for k in known}:
        return True
    alias = _NAV_NAME_ALIASES.get(dl)
    if alias and (alias in known or alias.lower() in {k.lower() for k in known}):
        return True
    return False


def resolve_identity_against_sources(
    identity: Dict[str, str], trusted: Dict[str, Any],
) -> Optional[str]:
    """Resolve one step identity against the trusted artifacts (Task 3.1).

    Returns None when the identity is covered (→ the probe may execute);
    otherwise the canonical not_run_reason for the miss:
      - artifact_missing — the artifact backing the field is absent/unusable
        (rebuild prompt: run the source-driven entry);
      - registry_drift — artifacts exist but the identity is not covered
        (rebuild prompt: registry/census drift repair).

    There is deliberately NO guessed-label fallback: a miss NEVER probes.
    """
    menu_path = identity.get("menu_path", "")
    if menu_path:
        sources_present = (
            trusted.get("nav_present")
            or trusted.get("registry_present")
            or trusted.get("census_present")
        )
        nav_unusable_only = (
            trusted.get("nav_present")
            and not trusted.get("nav_usable")
            and not trusted.get("registry_present")
            and not trusted.get("census_present")
        )
        if not sources_present or nav_unusable_only:
            return REASON_ARTIFACT_MISSING
        known = (
            trusted.get("nav_labels", set())
            | trusted.get("registry_labels", set())
            | trusted.get("census_labels", set())
        )
        leaf = _menu_path_leaf(menu_path)
        if not (
            _nav_leaf_matches(leaf, known)
            or _nav_leaf_matches(menu_path, known)
        ):
            return REASON_REGISTRY_DRIFT
    for field in ("label", "text", "title"):
        value = identity.get(field, "")
        if not value:
            continue
        if trusted.get("registry_present") or trusted.get("census_present"):
            known = trusted.get("registry_labels", set()) | trusted.get(
                "census_labels", set())
            if value not in known:
                return REASON_REGISTRY_DRIFT
            continue
        return REASON_ARTIFACT_MISSING
    return None


def build_login_smoke_repair_entry(
    target: str, actual: str, project: str = "",
) -> Dict[str, Any]:
    """The ONE environment-level repair entry for a failed login smoke.

    Spec scenario "环境不可用时 precheck 整体 not_run（未认证语义）" +
    Task 3.3 exact shape. The parallel repair-queue collector picks this up
    from the precheck result payload (repair_entries).
    """
    return {
        "case_id": None,
        "step_no": None,
        "root_cause": REASON_AUTH_UNAVAILABLE,
        "stage": "precheck",
        "environment_level": True,
        "evidence": {
            "probe": "login_smoke",
            "target": target,
            "expected": "authenticated session",
            "actual": actual,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        "suggested_fix": (
            f"Provide {project} SUT login credentials (dual-entry breakpoint "
            f"#11 OPS GAP: platform realm != SUT realm)"
        ),
        "fixable": "requires_source_driven",
    }


# ── P-SameSource-BuiltinPlaceholders (2026-09-05) ────────────────────────────
# The runtime resolves builtin placeholders ({timestamp}, {random}, …) at
# preprocess time via C# BuiltinVariableManager ({timestamp} = Unix seconds —
# YiSha.Business/YiSha.Service/AIMCPPlaywright/BuiltinVariableManager.cs).
# Precheck previously executed the RAW value (e.g. fill "AutoTest-{timestamp}").
# Two same-source violations followed:
#   1. Precheck created/queried data under a token the runtime would never
#      use (and vice versa) — precheck verdicts diverge from runtime behavior.
#   2. Every precheck run reused the SAME literal token, so a leftover row
#      from an earlier precheck matched the negative assertion ("Element
#      unexpectedly found: AutoTest-{timestamp}" — TaskBoard P27 step2, the
#      2026-09-05 16:09 dealforce run): a self-inflicted false failure.
# Fix: resolve placeholders ONCE PER CASE (runtime parity — ResolvedValue is
# fixed per run, so every step of a case sees the same timestamp) using the
# SAME formats as BuiltinVariableManager. Unknown {…} tokens stay untouched.
_BUILTIN_PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")

_BUILTIN_PLACEHOLDER_RESOLVERS = {
    "timestamp": lambda now: str(int(now.timestamp())),
    "timestamp_ms": lambda now: str(int(now.timestamp() * 1000)),
    "datetime": lambda now: now.strftime("%Y-%m-%dT%H:%M:%S.")
    + f"{now.microsecond // 1000:03d}",
    "date": lambda now: now.strftime("%Y-%m-%d"),
    "time": lambda now: now.strftime("%H:%M:%S"),
    "guid": lambda now: str(uuid.uuid4()),
    "uuid": lambda now: uuid.uuid4().hex,
    "random": lambda now: str(random.randint(0, 999999)),
}


def _make_case_builtin_values() -> Dict[str, str]:
    """One value per builtin per CASE (runtime parity: ResolvedValue is fixed
    per run, so all steps of a case see the same timestamp)."""
    now = datetime.now()
    return {name: fn(now) for name, fn in _BUILTIN_PLACEHOLDER_RESOLVERS.items()}


def _resolve_builtin_token(name: str, values: Dict[str, str]) -> Optional[str]:
    """Resolve one placeholder token ({name} / {random_N}) or None to keep raw."""
    if name in values:
        return values[name]
    m = re.fullmatch(r"random_(\d+)", name)
    if m:
        digits = int(m.group(1))
        if 1 <= digits <= 18:
            return str(random.randint(10 ** (digits - 1), 10 ** digits - 1))
    return None


def _deep_resolve_builtin_placeholders(obj: Any, values: Dict[str, str]) -> Any:
    """Walk a step dict/list tree and substitute builtin placeholders in-place.

    Only known builtin names are replaced; unknown {…} tokens pass through
    untouched (mirrors the C# resolver's unknown-token behavior).
    """
    if isinstance(obj, str):
        if "{" not in obj:
            return obj

        def _sub(m: "re.Match[str]") -> str:
            resolved = _resolve_builtin_token(m.group(1), values)
            return resolved if resolved is not None else m.group(0)

        return _BUILTIN_PLACEHOLDER_RE.sub(_sub, obj)
    if isinstance(obj, dict):
        for k, v in obj.items():
            obj[k] = _deep_resolve_builtin_placeholders(v, values)
        return obj
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            obj[i] = _deep_resolve_builtin_placeholders(v, values)
        return obj
    return obj


async def _default_execute_step(
    page: Any, sample_code: str, timeout_sec: int = PER_CASE_TIMEOUT_SEC,
) -> Tuple[bool, str, Optional[str]]:
    """Execute a step's sample_code against a Playwright page.

    Mirrors ``playwright_manager._execute_script_on_page``:
      1. Build exec environment (loc) with page/browser/context/playwright.
      2. Inject probe functions (best-effort — skip on import failure).
      3. ``exec(sample_code, loc)`` — defines ``async def __exec__()`` in loc.
      4. Inject externalized helpers via ``helper_bundle.inject_helpers_to_exec_env``
         (best-effort, P-Fix-InjectAfterExec order — after exec, helpers win
         on conflict).
      5. ``await asyncio.wait_for(loc['__exec__'](), timeout=timeout_sec)``.

    Args:
        page: Playwright Page object.
        sample_code: Python source defining ``async def __exec__():``.
        timeout_sec: Per-step hard timeout.

    Returns:
        ``(success, error_message, error_kind)`` where:
          - ``success``: True if the step executed without raising.
          - ``error_message``: "" on success, else the exception string.
          - ``error_kind``: None on success, else one of:
              - ``"target_unreachable"`` — Playwright TimeoutError (element
                not found on page → target_unreachable_from_prior_step_state).
              - ``"step_execution_error"`` — any other exception.
              - ``"timeout"`` — asyncio.TimeoutError (step took too long).
    """
    # Build exec environment (mirrors playwright_manager L1425-L1430)
    loc: Dict[str, Any] = {
        "page": page,
        # browser/context/playwright are not always available in tests;
        # the sample_code should only rely on `page` for step execution.
        "browser": getattr(page, "_browser", None),
        "context": getattr(page, "_context", None),
        "playwright": getattr(page, "_playwright", None),
    }
    # Inject probe functions (best-effort — mirrors playwright_manager L1437-L1443)
    try:
        from src.mcp_server.probes import inject_probes_to_exec_env
        loc = inject_probes_to_exec_env(loc)
    except Exception as e:
        logger.debug("[Precheck] probe injection skipped (non-fatal): %s", e)

    try:
        exec(sample_code, loc)
    except SyntaxError as e:
        return False, f"SyntaxError: {e}", "step_execution_error"

    # P-Fix-PrecheckHelperInjection: mirror playwright_manager's
    # P-Fix-InjectAfterExec — when helper externalization is enabled (P2,
    # default), sample_code contains NO inline helpers; they must be
    # injected into the exec namespace AFTER exec() (script-level defs first,
    # helpers win on conflict). Without this, every externalized helper call
    # raises NameError — e.g. dealforce batch precheck failed 159/216 cases
    # at step 1 with "name '_navigate_menu' is not defined".
    # Project is extracted from the intent JSON embedded in sample_code
    # (same canonical path as playwright_manager._extract_project_from_script).
    try:
        from src.mcp_server.helper_bundle import (
            extract_project_from_script,
            inject_helpers_to_exec_env,
            is_externalization_enabled,
            is_verify_script,
        )
        if is_externalization_enabled():
            _project = extract_project_from_script(sample_code)
            if _project:
                _is_verify = is_verify_script(sample_code)
                loc = inject_helpers_to_exec_env(loc, _project, verify=_is_verify)
            else:
                logger.debug(
                    "[Precheck] no project in sample_code intent JSON — "
                    "helpers NOT injected (NameError likely if the script "
                    "calls externalized helpers)"
                )
    except Exception as e:
        logger.debug("[Precheck] helper bundle injection skipped (non-fatal): %s", e)

    exec_fn = loc.get("__exec__")
    if exec_fn is None or not callable(exec_fn):
        return False, (
            "sample_code did not define `async def __exec__()` — cannot execute"
        ), "step_execution_error"

    try:
        # P-Fix-PrecheckReturnValue (2026-09-03): the executor templates'
        # contract is "RETURN a JSON string" — they never raise on
        # element-not-found (e.g. page_template navigate returns
        # {"status": "failed", "error": "Navigation target 'X' not found"}).
        # The old code discarded the return value and treated "no exception"
        # as success, so every step that failed gracefully was counted as
        # passed — batch 1015607531206090752: 92/100 cases precheck "passed"
        # while failing at runtime with 'Dashboard'/'Deliverable Type'/
        # '+ New Reference' not found (app UI had changed). Capture the
        # return value and inspect its JSON status field.
        _ret = await asyncio.wait_for(exec_fn(), timeout=timeout_sec)
        _ret_status, _ret_error = _parse_step_return_status(_ret)
        if _ret_status is not None and _ret_status != "passed":
            return False, _ret_error, "step_failed_status"
        return True, "", None
    except asyncio.TimeoutError:
        return False, (
            f"Step execution timed out ({timeout_sec}s)"
        ), "timeout"
    except Exception as e:
        # Distinguish Playwright TimeoutError (target not on page) from
        # other exceptions. Playwright's TimeoutError message typically
        # contains "Timeout" and "waiting for" (locator wait). We check
        # the class name to avoid importing playwright.error directly
        # (which would couple this module to Playwright's internals).
        exc_name = type(e).__name__
        exc_msg = str(e)
        if exc_name == "TimeoutError" or (
            "Timeout" in exc_msg and "waiting for" in exc_msg
        ):
            # P-Fix-PrecheckTransientRetry (2026-09-05): a Playwright
            # locator-wait timeout on an IDEMPOTENT setter (fill/select/
            # press — re-running overwrites the same value) is usually a
            # timing blip, not a broken element: the 2026-09-05 16:09
            # dealforce precheck Blocked 11 cases on "Locator.fill: Timeout
            # … waiting for locator(...)" while the same inputs accepted
            # fills moments later. Retry ONCE after a settle. Click is
            # deliberately NOT retryable (double-click risk: duplicate
            # rows / double-submit).
            if _is_retryable_locator_op(exc_msg):
                logger.warning(
                    "[Precheck-Retry] locator-wait timeout on idempotent op "
                    "(%.160s) — retrying step once after settle",
                    exc_msg,
                )
                await asyncio.sleep(1.5)
                try:
                    _ret2 = await asyncio.wait_for(exec_fn(), timeout=timeout_sec)
                    _s2, _e2 = _parse_step_return_status(_ret2)
                    if _s2 is None or _s2 == "passed":
                        logger.info("[Precheck-Retry] step passed on retry")
                        return True, "", None
                    return False, _e2, "step_failed_status"
                except asyncio.TimeoutError:
                    return False, (
                        f"Step execution timed out ({timeout_sec}s) (after 1 retry)"
                    ), "timeout"
                except Exception as e2:  # noqa: BLE001 — classified below
                    _n2, _m2 = type(e2).__name__, str(e2)
                    if _n2 == "TimeoutError" or (
                        "Timeout" in _m2 and "waiting for" in _m2
                    ):
                        return False, _m2, "target_unreachable"
                    return False, f"{_n2}: {_m2}", "step_execution_error"
            return False, exc_msg, "target_unreachable"
        return False, f"{exc_name}: {exc_msg}", "step_execution_error"


async def _default_capture_side_effect(page: Any, project: str) -> Dict[str, Any]:
    """Capture a side-effect snapshot via SideEffectDetector (P2-Task14 prefix-aware).

    Returns a dict with url, modal_count, tab_active, dom_hash keys. On
    failure (page closed, detector error), returns a minimal snapshot
    with ``_capture_error`` set so the precheck can still record a verdict.
    """
    try:
        from src.playwright_server.side_effect_detector import SideEffectDetector
        detector = SideEffectDetector(project=project)
        snap = await detector.capture_snapshot(page)
        return {
            "url": getattr(snap, "url", ""),
            "modal_count": getattr(snap, "modal_count", 0),
            "tab_active": getattr(snap, "tab_active", ""),
            "dom_hash": getattr(snap, "dom_hash", ""),
        }
    except Exception as e:
        return {"_capture_error": f"{type(e).__name__}: {e}"}


# ── Main class ───────────────────────────────────────────────────────────────


class RuntimeExecutabilityPrecheck:
    """Runtime executability precheck stage.

    See module docstring for the full design. The class is designed for
    testability: every external dependency (browser launch, sample_code
    building, step execution, side-effect capture) is an overridable hook
    so unit tests can inject mocks without launching a real browser.

    Construction:
        precheck = RuntimeExecutabilityPrecheck(project="testing_coworker")

    Run:
        results = await precheck.run(cases)

    Hooks (override in subclasses or via constructor for testing):
        - ``launch_browser`` — async, returns ``(browser, playwright)``
        - ``build_step_sample_code`` — sync, returns sample_code string
        - ``execute_step`` — async, returns ``(success, error_msg, error_kind)``
        - ``capture_side_effect`` — async, returns snapshot dict
    """

    def __init__(
        self,
        project: str,
        output_dir: Optional[Path] = None,
        *,
        depth: int = PRECHECK_DEPTH,
        per_case_timeout_sec: int = PER_CASE_TIMEOUT_SEC,
        # Concurrency: 1 = sequential (legacy, backward compatible).
        # N > 1 = N concurrent browser sessions via asyncio.gather + Semaphore.
        # The pipeline CLI default (3) matches RecordingCoordinator's
        # 3-concurrent-session limit (see OrchestratorEngine concurrency
        # config — Recording + Running share the 3-session browser pool).
        concurrency: int = 1,
        # Test-injectable hooks (production defaults set in _set_default_hooks)
        launch_browser=None,
        build_step_sample_code=None,
        execute_step=None,
        capture_side_effect=None,
        login=None,
    ) -> None:
        self.project = project
        # Resolve output_dir: notes/{project}/harness/ by default.
        if output_dir is None:
            output_dir = _SCRIPTS_DIR.parent / "notes" / project / "harness"
        self.output_dir = Path(output_dir)
        self.depth = depth
        self.per_case_timeout_sec = per_case_timeout_sec
        self.concurrency = max(1, concurrency)

        # Hook injection (for tests). Defaults are the module-level functions.
        self.launch_browser = launch_browser or _default_launch_browser
        self.build_step_sample_code = build_step_sample_code or (
            lambda step, step_variables=None: _default_build_step_sample_code(
                step, project, step_variables=step_variables,
            )
        )
        self.execute_step = execute_step or _default_execute_step
        self.capture_side_effect = capture_side_effect or (
            lambda page: _default_capture_side_effect(page, project)
        )
        # P1-Precheck-Login: login hook + cached storage_state.
        # login() is called once after browser launch; returns storage_state
        # dict (cookies + localStorage) or None on failure. Each case context
        # is created with this storage_state so it's pre-authenticated.
        self.login = login or (
            lambda browser: _default_login(browser, project)
        )
        self._storage_state: Optional[Dict[str, Any]] = None
        # In-context adapter login (2026-09-22): tri-state cache for "can the
        # DB supply login credentials?" (None = not probed yet).
        self._db_login_available: Optional[bool] = None
        # Registry-only path + freshness gates (Tasks 3.1–3.4):
        # _stage_not_run — set when a whole-stage gate trips (auth smoke /
        #   advisory routing signal); embedded in precheck_results.json as
        #   {"not_run": true, "not_run_reason": ...}.
        # _login_smoke_evidence — the ONE login smoke probe's evidence dict.
        # _trusted_sources — lazily loaded settled-artifact label indexes.
        self._stage_not_run: Optional[Dict[str, Any]] = None
        self._login_smoke_evidence: Optional[Dict[str, Any]] = None
        self._trusted_sources: Optional[Dict[str, Any]] = None

    def _db_login_ok(self) -> bool:
        """True when the DB can supply login credentials (probed once).

        Mirrors the login smoke's db_creds_available check; cached because
        _run_case consults it per case.
        """
        if self._db_login_available is None:
            try:
                from semantic_harness._00_config.project_config import (
                    ProjectConfig,
                )
                from semantic_harness._12_runtime_probe.harness_login import (
                    get_db_credentials,
                )
                pid = int(ProjectConfig.load(self.project).project_id or 0)
                self._db_login_available = get_db_credentials(pid) is not None
            except Exception as e:  # noqa: BLE001 — probe failure ⇒ False
                logger.debug("[Precheck] DB credential probe failed: %s", e)
                self._db_login_available = False
        return self._db_login_available

    # ── Public API ──────────────────────────────────────────────────────

    async def run(self, cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Run the precheck against a list of cases.

        When ``self.concurrency <= 1`` (default), runs cases SEQUENTIALLY
        with ONE shared browser session (legacy behavior — backward
        compatible). On browser crash mid-case, restarts the browser and
        marks the current case as ``precheck_result = "skipped"``.

        When ``self.concurrency > 1``, runs cases CONCURRENTLY with a pool
        of N isolated browser sessions using ``asyncio.gather`` +
        ``asyncio.Semaphore(N)``. Each concurrent worker gets its own
        browser session (separate browser process + separate contexts per
        case). See :meth:`_run_concurrent` for details.

        Args:
            cases: List of case dicts. Each case should have:
                - ``case_name`` (str): unique case identifier
                - ``start_url`` (str): URL to navigate to before step 1
                - ``steps`` (List[Dict]): case steps (each with ``action`` +
                  optional ``intent_hint``)
                - ``scenario_id`` (str, optional): for by_scenario reporting
                - ``page_name`` (str, optional): for diagnostics

        Returns:
            List of result dicts (one per case), each with:
                - ``case_name``: str
                - ``precheck_result``: "passed" | "failed" | "skipped"
                - ``precheck_failed_step``: int | None
                - ``precheck_failed_reason``: str | None
                - ``side_effects``: List[Dict] (per-step snapshots)
                - ``scenario_id``: str (echoed from input)
        """
        results: List[Dict[str, Any]] = []
        if not cases:
            logger.info("[Precheck] 0 cases — nothing to precheck")
            self._write_results(results)
            return results

        logger.info(
            "[Precheck] starting precheck for %d case(s) (project=%s, "
            "depth=%d, concurrency=%d)",
            len(cases), self.project, self.depth, self.concurrency,
        )

        # ── Task 3.3 gate: ONE login smoke probe at precheck start ────────
        # (credentials present? login form renders? post-login state reached?)
        # On failure the ENTIRE stage degrades to not_run(auth_unavailable):
        # unauthenticated per-case probes are not real evidence (the page
        # never renders), so MUST NOT emit per-case failed. Exactly ONE
        # environment-level repair entry is attached to the payload.
        not_run_rows = await self._login_smoke_gate(cases)
        if not_run_rows is not None:
            self._write_results(not_run_rows)
            self._log_summary(not_run_rows)
            return not_run_rows

        # ── Task 3.2 gate: cases-only advisory routing signal ─────────────
        # ontology_freshness_report.json carrying registry_stale=True +
        # not_run_reason (written by the cases-only ontology_audit) degrades
        # the whole stage to not_run with that reason — WITHOUT any probing.
        not_run_rows = self._freshness_signal_gate(cases)
        if not_run_rows is not None:
            self._write_results(not_run_rows)
            self._log_summary(not_run_rows)
            return not_run_rows

        # ── Task 3.2 gate: registry-vs-census drift > 20% ─────────────────
        # Affected cases (referencing census-missed identities) degrade to
        # not_run(registry_drift) INSTEAD of being probed/failed; the rest
        # probe normally.
        drift_rows, cases_to_probe = self._apply_drift_gate(cases)

        if cases_to_probe:
            if self.concurrency <= 1:
                probed = await self._run_sequential(cases_to_probe)
            else:
                probed = await self._run_concurrent(cases_to_probe, self.concurrency)
        else:
            probed = []
        results = drift_rows + probed

        # P-RootCauseRetry (2026-09-05): one bounded retry pass for cases
        # whose failure classified as 'environment' (goto timeout, fill
        # timeout where the locator resolved, browser crash). Merged in
        # place BEFORE _write_results/_log_summary so summary counts and
        # the persisted JSON always reflect the final merged list.
        results = await self._retry_environment_failures(results, cases)

        self._write_results(results)
        self._log_summary(results)
        return results

    # ── Whole-stage gates (Tasks 3.2 / 3.3) ─────────────────────────────

    async def _run_login_smoke(self) -> Dict[str, Any]:
        """ONE login smoke probe (Task 3.3): credentials present? login form
        renders? post-login state reached?

        Returns an evidence dict:
          {"status": "passed" | "auth_unavailable" | "inconclusive",
           "target": <login url>, "actual": <observed>, "detail": <stage>}
        "inconclusive" (browser launch failed) does NOT gate — the main pass
        will mark cases skipped for the infra issue; auth_unavailable gates
        the whole stage.
        """
        project = getattr(self, "project", "") or ""
        target = ""
        cfg = None
        try:
            from semantic_harness._00_config.project_config import ProjectConfig
            if project:
                cfg = ProjectConfig.load(project)
                target = cfg.login_url or cfg.dashboard_url or ""
        except Exception as exc:  # noqa: BLE001 — target URL is evidence only
            logger.debug("[Precheck] login smoke — config lookup failed: %s", exc)

        # 1. Credentials present? A saved SSO session counts (census probe
        #    writes storage_state.json for SSO-only projects).
        if _load_saved_sso_state(project):
            return {
                "status": "passed", "target": target,
                "actual": "authenticated session (saved SSO storage_state.json)",
                "detail": "saved_sso_session",
            }
        user = os.environ.get("HARNESS_LOGIN_USER", "").strip()
        password = (
            os.environ.get("HARNESS_LOGIN_PASSWORD", "").strip()
            or os.environ.get("HARNESS_LOGIN_PASS", "").strip()
        )
        creds_missing = not (user and password)
        # Harness login adapter (2026-09-22): DB credentials
        # (Environment + AgentAccountSecret) are now the PRIMARY source, so
        # the creds_missing verdict must not fire when the DB lookup can
        # supply credentials — a login failure with real credentials is
        # login_failed, not credentials_missing.
        db_creds_available = False
        try:
            from semantic_harness._12_runtime_probe.harness_login import (
                get_db_credentials,
            )
            project_id = int(getattr(cfg, "project_id", 0) or 0)
            db_creds_available = get_db_credentials(project_id) is not None
        except Exception as exc:  # noqa: BLE001 — verdict evidence only
            logger.debug(
                "[Precheck] login smoke — DB credential lookup failed: %s", exc
            )

        # 2+3. Login form renders + post-login state reached → delegate to
        # the login hook (the SAME probe the census/main pass uses) inside a
        # short-lived browser session.
        browser = pw = None
        try:
            browser, pw = await self._safe_launch_browser()
            if browser is None:
                return {
                    "status": "inconclusive", "target": target,
                    "actual": "browser launch failed — cannot probe login",
                    "detail": "browser_launch_failed",
                }
            try:
                state = await self.login(browser)
            except Exception as e:
                return {
                    "status": "auth_unavailable", "target": target,
                    "actual": f"login probe raised: {type(e).__name__}: {e}",
                    "detail": "login_probe_error",
                }
            if state:
                return {
                    "status": "passed", "target": target,
                    "actual": "authenticated session reached",
                    "detail": "login_succeeded",
                }
            if creds_missing and not db_creds_available:
                return {
                    "status": "auth_unavailable", "target": target,
                    "actual": (
                        "credentials missing: no DB credentials "
                        "(Environment/AgentAccountSecret) and HARNESS_LOGIN_USER/"
                        "HARNESS_LOGIN_PASSWORD not set and no saved "
                        "storage_state.json"
                    ),
                    "detail": "credentials_missing",
                }
            return {
                "status": "auth_unavailable", "target": target,
                "actual": (
                    "login form did not render or credentials rejected — "
                    "no authenticated session (see [Precheck] login warnings)"
                ),
                "detail": "login_failed",
            }
        finally:
            await self._safe_close_browser(browser, pw)

    async def _login_smoke_gate(
        self, cases: List[Dict[str, Any]],
    ) -> Optional[List[Dict[str, Any]]]:
        """Task 3.3: run the login smoke; on auth failure degrade the WHOLE
        stage to not_run(auth_unavailable) with exactly ONE environment-level
        repair entry and ZERO per-case failed rows. Returns the not_run rows,
        or None to proceed with the precheck."""
        smoke = await self._run_login_smoke()
        smoke["timestamp"] = datetime.now(timezone.utc).isoformat()
        self._login_smoke_evidence = smoke
        if smoke["status"] != "auth_unavailable":
            if smoke["status"] != "passed":
                logger.warning(
                    "[Precheck] login smoke inconclusive (%s) — proceeding "
                    "(infra issue, not an auth verdict)", smoke.get("detail"),
                )
            return None
        entry = build_login_smoke_repair_entry(
            target=smoke.get("target", ""),
            actual=smoke.get("actual", ""),
            project=getattr(self, "project", "") or "",
        )
        self._stage_not_run = {
            "not_run": True,
            "not_run_reason": REASON_AUTH_UNAVAILABLE,
            "repair_entries": [entry],
        }
        detail = (
            "precheck login smoke failed — unauthenticated probes are not "
            f"real evidence (page never rendered): {smoke.get('actual', '')}"
        )
        rows = [self._make_not_run_result(c, REASON_AUTH_UNAVAILABLE, detail)
                for c in cases]
        logger.error(
            "[Precheck] LOGIN SMOKE FAILED — whole precheck stage degraded "
            "to not_run(auth_unavailable) for %d case(s); no per-case failed "
            "verdicts emitted. Environment-level repair entry attached "
            "(suggested_fix: provide SUT credentials). Evidence: %s",
            len(cases), json.dumps(entry["evidence"], ensure_ascii=False),
        )
        return rows

    def _read_freshness_routing_signal(self) -> Optional[Dict[str, Any]]:
        """Task 3.2: read ontology_freshness_report.json and return the
        cases-only advisory routing signal when it carries
        ``registry_stale: true`` + a canonical not_run_reason. Written by
        run_ontology_audit's advisory path (build_cases_only_advisory_report
        / advisory_registry_stale). Any read problem → None (never gates)."""
        out_dir = getattr(self, "output_dir", None)
        if out_dir is None:
            return None
        report = _read_json(Path(out_dir) / FRESHNESS_REPORT_FILENAME)
        if not isinstance(report, dict):
            return None
        if report.get("registry_stale") is not True:
            return None
        reason = report.get("not_run_reason")
        if reason not in NOT_RUN_REASONS:
            # registry_stale without a usable reason still degrades — the
            # settled-artifact state is untrustworthy by definition.
            reason = REASON_REGISTRY_DRIFT
        # Structural-absence downgrade (2026-09-22): the gate's rationale is
        # "rebuild the source-driven artifacts before probing" — but an
        # EXTERNAL SUT (no FE source declared) can never build
        # element_registry.json, so gating would be a permanent deadlock and
        # precheck would never probe (flow_tms evidence: registry absent
        # while the in-context adapter login fully works). Registry absence
        # there is structural, not drift: downgrade to a warning and let
        # probing proceed. Steps that DO carry schema identities are still
        # gated per-step (Task 3.1), so the honesty of the degradation is
        # preserved at the granularity that matters.
        if not self._registry_rebuild_possible():
            logger.warning(
                "[Precheck] freshness signal registry_stale=true downgraded — "
                "project %s declares no FE source (external SUT): registry "
                "absence is structural, not drift; probing proceeds "
                "(per-step identity gate still applies)", self.project,
            )
            return None
        return {"not_run_reason": reason, "report": report}

    def _registry_rebuild_possible(self) -> bool:
        """True when the project declares FE source inputs — a missing
        element_registry is then a rebuild-pending state and the stage-level
        freshness gate rationale holds. Unknown config → True (conservative:
        keeps the pre-existing gating semantics)."""
        try:
            from semantic_harness._00_config.project_config import ProjectConfig
            cfg = ProjectConfig.load(self.project)
        except Exception as e:  # noqa: BLE001 — no config: gate as before
            logger.debug(
                "[Precheck] project config unavailable for freshness "
                "downgrade check: %s", e,
            )
            return True
        return str(cfg.fe_src_path).strip() not in ("", ".")

    def _freshness_signal_gate(
        self, cases: List[Dict[str, Any]],
    ) -> Optional[List[Dict[str, Any]]]:
        """Task 3.2: when the advisory routing signal is present, degrade the
        whole stage to not_run(reason) WITHOUT probing."""
        signal = self._read_freshness_routing_signal()
        if signal is None:
            return None
        reason = signal["not_run_reason"]
        report = signal["report"]
        detail = (
            "ontology_freshness_report registry_stale routing signal — "
            f"source-driven artifacts need a rebuild before probing "
            f"(verdict={report.get('verdict', '')!r}, "
            f"detail={str(report.get('detail', ''))[:200]!r})"
        )
        rows = [self._make_not_run_result(c, reason, detail) for c in cases]
        # Stamp the stage-level not_run contract so _write_results embeds
        # {"not_run": true, "not_run_reason": reason} in the payload.
        self._stage_not_run = {"not_run": True, "not_run_reason": reason}
        logger.warning(
            "[Precheck] FRESHNESS GATE — registry_stale routing signal "
            "(not_run_reason=%s): whole precheck stage degraded to not_run "
            "for %d case(s) WITHOUT probing. %s",
            reason, len(cases), detail,
        )
        return rows

    def _load_drift_state(self) -> Optional[Dict[str, Any]]:
        """Task 3.2: compute element_registry vs runtime census drift.
        Returns {"drift_rate", "missing_labels"} or None when either artifact
        is missing/unusable (the advisory signal gate covers cases-only)."""
        out_dir = getattr(self, "output_dir", None)
        if out_dir is None:
            return None
        out_dir = Path(out_dir)
        registry = _read_json(out_dir / REGISTRY_FILENAME)
        if not registry or not _iter_registry_elements(registry):
            return None
        census = _read_json(out_dir / CENSUS_FILENAME)
        if census is None:
            return None
        usable, _ = _census_is_usable(census)
        if not usable:
            return None
        freshness = compute_freshness(registry, census)
        missing_labels = {
            str(m.get("label", "")).strip()
            for m in freshness.get("missing", [])
            if str(m.get("label", "")).strip()
        }
        return {
            "drift_rate": float(freshness.get("drift_rate", 0.0)),
            "missing_labels": missing_labels,
        }

    def _case_identity_labels(self, case: Dict[str, Any]) -> set:
        """All identity labels a case's (depth-capped) steps declare — the
        same schema fields the probe/execution layer reads."""
        labels: set = set()
        for step in (case.get("steps") or [])[: getattr(self, "depth", PRECHECK_DEPTH)]:
            identity = _extract_step_identity(step)
            if not identity:
                continue
            for field in ("menu_path", "label", "text", "title"):
                value = identity.get(field, "")
                if value:
                    labels.add(value)
                    if field == "menu_path":
                        leaf = _menu_path_leaf(value)
                        if leaf:
                            labels.add(leaf)
        return labels

    def _apply_drift_gate(
        self, cases: List[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Task 3.2: split cases into (affected not_run rows, cases to probe)
        when the registry-vs-census drift exceeds PRECHECK_DRIFT_THRESHOLD."""
        state = self._load_drift_state()
        if not state or state["drift_rate"] <= PRECHECK_DRIFT_THRESHOLD:
            return [], cases
        missing = state["missing_labels"]
        affected: List[Dict[str, Any]] = []
        to_probe: List[Dict[str, Any]] = []
        for case in cases:
            if self._case_identity_labels(case) & missing:
                affected.append(case)
            else:
                to_probe.append(case)
        if affected:
            detail = (
                f"registry-vs-census drift {state['drift_rate']:.1%} exceeds "
                f"the {PRECHECK_DRIFT_THRESHOLD:.0%} precheck gate — case "
                f"references census-missed identities; rebuild the "
                f"source-driven artifacts (rebuild prompt, no guessed-label "
                f"probe)"
            )
            rows = [self._make_not_run_result(c, REASON_REGISTRY_DRIFT, detail)
                    for c in affected]
            logger.warning(
                "[Precheck] DRIFT GATE — drift %.1f%% > %.0f%%: %d of %d "
                "affected case(s) degraded to not_run(registry_drift); %d "
                "case(s) still probe",
                state["drift_rate"] * 100, PRECHECK_DRIFT_THRESHOLD * 100,
                len(affected), len(cases), len(to_probe),
            )
            return rows, to_probe
        logger.warning(
            "[Precheck] DRIFT GATE — drift %.1f%% > %.0f%% but no case "
            "references the drifted identities; all %d case(s) probe",
            state["drift_rate"] * 100, PRECHECK_DRIFT_THRESHOLD * 100,
            len(cases),
        )
        return [], cases

    # ── Registry-only resolution (Task 3.1) ─────────────────────────────

    def _get_trusted_sources(self) -> Dict[str, Any]:
        """Lazily load (once) the settled-artifact label indexes."""
        if self._trusted_sources is None:
            self._trusted_sources = load_trusted_sources(
                Path(getattr(self, "output_dir", ".") or ".")
            )
        return self._trusted_sources

    def _resolve_case_identities(
        self, case: Dict[str, Any], steps: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Task 3.1: resolve every depth-capped step's identity against the
        settled source-driven artifacts BEFORE any probe.

        Returns a not_run result on the FIRST registry miss (rebuild prompt —
        never a guessed-label live probe), or None when all identities are
        covered (or the steps carry none)."""
        trusted = self._get_trusted_sources()
        for idx, step in enumerate(steps, 1):
            identity = _extract_step_identity(step)
            if not identity:
                continue
            miss = resolve_identity_against_sources(identity, trusted)
            if miss is None:
                continue
            declared = next(
                (identity[f] for f in ("menu_path", "label", "text", "title")
                 if identity.get(f)),
                "",
            )
            field = next(
                (f for f in ("menu_path", "label", "text", "title")
                 if identity.get(f) == declared),
                "identity",
            )
            detail = (
                f"registry miss at step {idx}: {field}={declared!r} not found "
                f"in element_registry/runtime census/nav_menu_inventory — "
                f"rebuild the source-driven artifacts (guessed-label probes "
                f"are removed, spec repair-cases-only-pipeline-drop-gates 3.1)"
            )
            logger.info(
                "[Precheck] registry miss — case '%s' degraded to "
                "not_run(%s): %s",
                case.get("case_name", "<unknown>"), miss, detail,
            )
            return self._make_not_run_result(case, miss, detail)
        return None

    def _not_run_all(
        self, cases: List[Dict[str, Any]], reason: str, detail: str,
    ) -> List[Dict[str, Any]]:
        return [self._make_not_run_result(c, reason, detail) for c in cases]

    async def _retry_environment_failures(
        self, results: List[Dict[str, Any]], cases: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """P-RootCauseRetry: one bounded retry pass for environment failures.

        After the main pass, re-run each case whose failed result has
        ``root_cause == "environment"`` exactly ONCE via the same
        ``_precheck_one_case`` path. Sequential re-run (simple + bounded) —
        environment failures are rare, so a single browser session suffices.

        Merge policy:
          - retry passed → replace the original result; stamp ``retried=True``
            and ``first_failure_reason`` = the original failure reason.
          - retry still failed/skipped → keep the NEW result; stamp
            ``retried=True`` and ``first_failure_reason``.
          - Non-environment failures are untouched.

        Called once from :meth:`run` — capped at exactly one attempt per case
        (no recursion).
        """
        cases_by_name: Dict[str, Dict[str, Any]] = {}
        for case in cases:
            _name = case.get("case_name", "")
            if _name and _name not in cases_by_name:
                cases_by_name[_name] = case

        retry_targets: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for result in results:
            if (
                result.get("precheck_result") == "failed"
                and result.get("root_cause") == ROOT_CAUSE_ENVIRONMENT
            ):
                case = cases_by_name.get(result.get("case_name", ""))
                if case is not None:
                    retry_targets.append((case, result))

        if not retry_targets:
            return results

        logger.info(
            "[Precheck] environment retry — re-running %d case(s) once "
            "(root_cause=environment)", len(retry_targets),
        )
        browser = None
        pw = None
        try:
            browser, pw = await self._safe_launch_browser()
            if browser is None:
                logger.error(
                    "[Precheck] environment retry — browser launch failed; "
                    "keeping original results",
                )
                return results
            try:
                self._storage_state = await self.login(browser)
            except Exception as e:
                logger.warning(
                    "[Precheck] environment retry — login raised: %s", e,
                )
                self._storage_state = None

            for case, original in retry_targets:
                case_name = case.get("case_name", "<unknown>")
                try:
                    new_result = await asyncio.wait_for(
                        self._precheck_one_case(browser, case),
                        timeout=self.per_case_timeout_sec,
                    )
                except asyncio.TimeoutError:
                    logger.error(
                        "[Precheck] environment retry — case '%s' exceeded "
                        "%ds — keeping skipped result",
                        case_name, self.per_case_timeout_sec,
                    )
                    new_result = self._make_skipped_result(
                        case, f"case_timeout_{self.per_case_timeout_sec}s",
                    )
                except Exception as e:
                    logger.exception(
                        "[Precheck] environment retry — unexpected error "
                        "prechecking '%s'", case_name,
                    )
                    new_result = self._make_skipped_result(
                        case,
                        f"precheck_harness_error: {type(e).__name__}: {e}",
                    )

                # Same drift annotation as the main pass so the merged
                # result carries the full result schema.
                new_result = self._annotate_ui_drift(new_result, case)
                new_result["retried"] = True
                new_result["first_failure_reason"] = original.get(
                    "precheck_failed_reason",
                )
                if new_result.get("precheck_result") == "passed":
                    logger.info(
                        "[Precheck] environment retry — '%s' passed on retry "
                        "(first_failure_reason=%s)",
                        case_name, new_result["first_failure_reason"],
                    )
                else:
                    logger.warning(
                        "[Precheck] environment retry — '%s' still %s on "
                        "retry (first_failure_reason=%s)",
                        case_name, new_result.get("precheck_result"),
                        new_result["first_failure_reason"],
                    )
                # Merge: replace the original result (by identity) so the
                # results order stays stable.
                for idx, r in enumerate(results):
                    if r is original:
                        results[idx] = new_result
                        break
        finally:
            await self._safe_close_browser(browser, pw)

        return results

    async def _run_sequential(
        self, cases: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Sequential precheck — ONE shared browser across all cases.

        Legacy path (concurrency=1). Backward compatible — the behavior is
        identical to the pre-concurrency implementation. On browser crash
        mid-case, restarts the browser and marks the current case as
        ``precheck_result = "skipped"`` (environment issue).
        """
        results: List[Dict[str, Any]] = []
        browser = None
        pw = None
        try:
            browser, pw = await self._safe_launch_browser()
            if browser is None:
                # Browser launch failed — mark ALL cases as skipped.
                logger.error(
                    "[Precheck] browser launch failed — marking all %d "
                    "case(s) as skipped (environment issue)", len(cases),
                )
                for case in cases:
                    results.append(self._make_skipped_result(
                        case, "browser_launch_failed",
                    ))
                return results

            # P1-Precheck-Login: log in once after browser launch, cache
            # storage_state for all case contexts. Non-fatal: if login fails,
            # cases will likely fail at page.goto (frontend redirects to
            # /login), but the precheck still runs so we get the verdict.
            try:
                self._storage_state = await self.login(browser)
                if self._storage_state:
                    logger.info("[Precheck] login succeeded — storage_state cached for %d case(s)", len(cases))
                else:
                    logger.warning("[Precheck] login returned None — cases may fail at page.goto")
            except Exception as e:
                logger.warning("[Precheck] login raised: %s — cases may fail at page.goto", e)
                self._storage_state = None

            for idx, case in enumerate(cases, 1):
                case_name = case.get("case_name", f"<case #{idx}>")
                logger.info(
                    "[Precheck] [%d/%d] prechecking '%s'",
                    idx, len(cases), case_name,
                )
                # Check if browser is still alive; if not, restart.
                if not self._browser_alive(browser):
                    logger.warning(
                        "[Precheck] browser crashed before case '%s' — "
                        "restarting", case_name,
                    )
                    # Mark the case that was running when crash happened is
                    # NOT applicable here (crash detected at case boundary).
                    # But per spec, on crash mid-case → skipped. Since we
                    # detect at boundary, this case can still run after restart.
                    new_browser, new_pw = await self._safe_launch_browser()
                    if new_browser is None:
                        # Restart failed — mark this + remaining cases skipped.
                        logger.error(
                            "[Precheck] browser restart failed — marking "
                            "'%s' + %d remaining case(s) as skipped",
                            case_name, len(cases) - idx,
                        )
                        results.append(self._make_skipped_result(
                            case, "browser_restart_failed",
                        ))
                        for remaining in cases[idx:]:
                            results.append(self._make_skipped_result(
                                remaining, "browser_restart_failed",
                            ))
                        break
                    # Close the dead browser (best-effort) + swap in new one.
                    await self._safe_close_browser(browser, pw)
                    browser, pw = new_browser, new_pw
                    # Re-login after browser restart (new browser = no session).
                    try:
                        self._storage_state = await self.login(browser)
                        if self._storage_state:
                            logger.info("[Precheck] re-login succeeded after browser restart")
                        else:
                            logger.warning("[Precheck] re-login returned None after restart")
                    except Exception as e:
                        logger.warning("[Precheck] re-login failed after restart: %s", e)
                        self._storage_state = None

                # Run the case precheck with a hard timeout.
                try:
                    result = await asyncio.wait_for(
                        self._precheck_one_case(browser, case),
                        timeout=self.per_case_timeout_sec,
                    )
                except asyncio.TimeoutError:
                    logger.error(
                        "[Precheck] case '%s' exceeded %ds — marking skipped",
                        case_name, self.per_case_timeout_sec,
                    )
                    result = self._make_skipped_result(
                        case, f"case_timeout_{self.per_case_timeout_sec}s",
                    )
                except Exception as e:
                    # m4: Browser crash recovery — detect Playwright browser-
                    # crash exceptions (TargetClosedError, Error + dead
                    # browser) and recover by marking the case skipped with
                    # reason "browser_crashed", then restarting the browser
                    # session so subsequent cases can run. Already-run case
                    # results are kept in `results` (appended below); the
                    # crashed case is NOT re-run, and we continue from the
                    # NEXT case on the next loop iteration.
                    if self._is_browser_crash_error(e, browser):
                        logger.warning(
                            "[Precheck] browser crashed during case '%s' "
                            "(%s: %s) — marking skipped (browser_crashed), "
                            "restarting browser session",
                            case_name, type(e).__name__, e,
                        )
                        result = self._make_skipped_result(
                            case, "browser_crashed",
                        )
                        # Restart: close dead browser, launch a new one so
                        # subsequent cases can run.
                        await self._safe_close_browser(browser, pw)
                        new_browser, new_pw = await self._safe_launch_browser()
                        if new_browser is not None:
                            browser, pw = new_browser, new_pw
                            # Re-login after restart (new browser = no session).
                            try:
                                self._storage_state = await self.login(browser)
                                if self._storage_state:
                                    logger.info(
                                        "[Precheck] re-login succeeded after "
                                        "browser crash restart",
                                    )
                                else:
                                    logger.warning(
                                        "[Precheck] re-login returned None after "
                                        "browser crash restart",
                                    )
                            except Exception as le:
                                logger.warning(
                                    "[Precheck] re-login failed after browser "
                                    "crash restart: %s", le,
                                )
                                self._storage_state = None
                        else:
                            # Restart failed — next iteration's _browser_alive
                            # check (line above) will mark remaining cases as
                            # skipped via the browser_restart_failed path.
                            logger.error(
                                "[Precheck] browser restart failed after crash "
                                "during '%s' — remaining cases may be skipped",
                                case_name,
                            )
                            browser, pw = None, None
                    else:
                        # Unexpected error in the precheck harness itself (NOT
                        # a step execution error — those are caught inside
                        # _precheck_one_case). Mark as skipped (environment issue).
                        logger.exception(
                            "[Precheck] unexpected error prechecking '%s'", case_name,
                        )
                        result = self._make_skipped_result(
                            case, f"precheck_harness_error: {type(e).__name__}: {e}",
                        )

                # If the browser died during this case (e.g. page crash),
                # upgrade the result to "skipped" with a crash note.
                if not self._browser_alive(browser) and result["precheck_result"] == "failed":
                    logger.warning(
                        "[Precheck] browser died during case '%s' — "
                        "upgrading failed → skipped (environment issue)",
                        case_name,
                    )
                    result = self._make_skipped_result(
                        case, "browser_crash_during_case",
                    )

                # P5-UiDrift: annotate every result (same as the concurrent
                # path's _worker) so both execution modes stamp drift status.
                results.append(self._annotate_ui_drift(result, case))
                logger.info(
                    "[Precheck] [%d/%d] '%s' → %s%s",
                    idx, len(cases), case_name, result["precheck_result"],
                    (f" (step={result['precheck_failed_step']})"
                     if result["precheck_failed_step"] else ""),
                )
        finally:
            await self._safe_close_browser(browser, pw)

        return results

    async def _run_concurrent(
        self, cases: List[Dict[str, Any]], concurrency: int,
    ) -> List[Dict[str, Any]]:
        """Concurrent precheck — N isolated browser sessions via gather + Semaphore.

        Launches ``min(concurrency, len(cases))`` browser sessions up front
        (each with its own login + storage_state). Cases are then run as
        ``asyncio.gather`` tasks, with an ``asyncio.Semaphore(N)`` limiting
        how many run at once. Each task borrows a browser from a pool
        (``asyncio.Queue``) and returns it when done — this reuses browsers
        across cases (key for performance: launch + login once, run many
        cases), unlike a naive browser-per-case approach.

        Each browser session is fully isolated: separate browser process,
        separate login, separate cookie jar, separate per-case contexts.
        This matches the "separate runGuid, separate context" isolation
        requirement — no state leaks between concurrent workers.

        The 3-concurrent-session default (set via the pipeline CLI) matches
        RecordingCoordinator's 3-concurrent-session limit (see
        OrchestratorEngine concurrency config — Recording + Running share
        the 3-session browser pool). Exceeding 3 would contend with
        recording sessions for browser resources.

        Per-case failures are NON-BLOCKING — a worker error (timeout,
        harness exception, browser crash) is logged and the case is marked
        ``"skipped"``; other workers continue. If a browser dies mid-case,
        a replacement is launched to maintain the concurrency level for
        remaining cases.

        Results are sorted by ``case_name`` after gather for stable,
        reproducible output (concurrent completion order is nondeterministic).

        Args:
            cases: List of case dicts (same schema as :meth:`_run_sequential`).
            concurrency: Max number of concurrent browser sessions (N).

        Returns:
            List of result dicts, sorted by case_name.
        """
        # Cap concurrency at case count (no point having more browsers than
        # cases — extra sessions would just idle in the pool).
        actual_n = min(concurrency, len(cases))

        # ── Phase 1: Launch N browser sessions ─────────────────────────
        # Each session = {browser, pw, storage_state}. Sessions are isolated:
        # separate browser process, separate login, separate cookie jar.
        sessions: List[Dict[str, Any]] = []
        for i in range(actual_n):
            browser, pw = await self._safe_launch_browser()
            if browser is None:
                logger.error(
                    "[Precheck] concurrent — browser session #%d launch "
                    "failed (will proceed with %d session(s))",
                    i + 1, len(sessions),
                )
                continue
            try:
                storage_state = await self.login(browser)
                if storage_state:
                    logger.info(
                        "[Precheck] concurrent — session #%d login OK", i + 1,
                    )
                else:
                    logger.warning(
                        "[Precheck] concurrent — session #%d login returned "
                        "None (cases may fail at page.goto)", i + 1,
                    )
            except Exception as e:
                logger.warning(
                    "[Precheck] concurrent — session #%d login raised: %s",
                    i + 1, e,
                )
                storage_state = None
            sessions.append({
                "browser": browser, "pw": pw, "storage_state": storage_state,
            })

        if not sessions:
            # All browser launches failed — mark ALL cases skipped.
            logger.error(
                "[Precheck] concurrent — all %d browser session(s) failed to "
                "launch — marking all %d case(s) as skipped",
                actual_n, len(cases),
            )
            return [
                self._make_skipped_result(c, "browser_launch_failed")
                for c in cases
            ]

        logger.info(
            "[Precheck] concurrent — %d browser session(s) ready for %d "
            "case(s) (concurrency=%d)",
            len(sessions), len(cases), len(sessions),
        )

        # ── Phase 2: Distribute cases via Semaphore + browser pool ──────
        # The Semaphore limits how many case-tasks run at once (<= N). The
        # browser pool (asyncio.Queue) lends out a browser to each case-task
        # and receives it back when done. This reuses browsers across cases
        # (key for performance: launch + login once, run many cases).
        pool: "asyncio.Queue[Dict[str, Any]]" = asyncio.Queue()
        for s in sessions:
            await pool.put(s)
        sem = asyncio.Semaphore(len(sessions))

        async def _worker(case: Dict[str, Any]) -> Dict[str, Any]:
            case_name = case.get("case_name", "<unknown>")
            async with sem:
                session = await pool.get()
                browser = session["browser"]
                try:
                    try:
                        result = await asyncio.wait_for(
                            self._precheck_one_case(
                                browser, case,
                                storage_state=session["storage_state"],
                            ),
                            timeout=self.per_case_timeout_sec,
                        )
                    except asyncio.TimeoutError:
                        logger.error(
                            "[Precheck] concurrent — case '%s' exceeded %ds "
                            "— marking skipped",
                            case_name, self.per_case_timeout_sec,
                        )
                        result = self._make_skipped_result(
                            case, f"case_timeout_{self.per_case_timeout_sec}s",
                        )
                    except Exception as e:
                        # Unexpected harness error (NOT a step execution
                        # error — those are caught inside _precheck_one_case).
                        logger.exception(
                            "[Precheck] concurrent — unexpected error "
                            "prechecking '%s'", case_name,
                        )
                        result = self._make_skipped_result(
                            case,
                            f"precheck_harness_error: {type(e).__name__}: {e}",
                        )

                    # If the browser died during this case, upgrade
                    # failed → skipped (environment issue, not case issue).
                    if (
                        not self._browser_alive(browser)
                        and result["precheck_result"] == "failed"
                    ):
                        logger.warning(
                            "[Precheck] concurrent — browser died during "
                            "case '%s' — upgrading failed → skipped",
                            case_name,
                        )
                        result = self._make_skipped_result(
                            case, "browser_crash_during_case",
                        )
                    logger.info(
                        "[Precheck] concurrent — '%s' → %s%s",
                        case_name, result["precheck_result"],
                        (f" (step={result['precheck_failed_step']})"
                         if result["precheck_failed_step"] else ""),
                    )
                    return self._annotate_ui_drift(result, case)
                finally:
                    # Return browser to pool if still alive; otherwise launch
                    # a replacement so concurrency is maintained for the
                    # remaining queued cases.
                    if self._browser_alive(browser):
                        await pool.put(session)
                    else:
                        logger.warning(
                            "[Precheck] concurrent — browser for '%s' died — "
                            "launching replacement", case_name,
                        )
                        await self._safe_close_browser(browser, session["pw"])
                        new_browser, new_pw = await self._safe_launch_browser()
                        if new_browser is not None:
                            try:
                                new_ss = await self.login(new_browser)
                            except Exception as e:
                                logger.warning(
                                    "[Precheck] concurrent — replacement "
                                    "login failed: %s", e,
                                )
                                new_ss = None
                            await pool.put({
                                "browser": new_browser, "pw": new_pw,
                                "storage_state": new_ss,
                            })
                        else:
                            logger.error(
                                "[Precheck] concurrent — replacement launch "
                                "failed; pool shrinks by 1",
                            )

        tasks = [asyncio.ensure_future(_worker(c)) for c in cases]
        raw_results = await asyncio.gather(*tasks, return_exceptions=True)

        # ── Phase 3: Close all browser sessions remaining in pool ───────
        while not pool.empty():
            s = await pool.get()
            await self._safe_close_browser(s["browser"], s["pw"])

        # ── Phase 4: Process results ────────────────────────────────────
        # _worker catches its own exceptions, but gather(return_exceptions=
        # =True) is a defensive safety net — any exception that leaked
        # becomes a skipped result so the batch never fails wholesale.
        results: List[Dict[str, Any]] = []
        for r in raw_results:
            if isinstance(r, BaseException):
                logger.error(
                    "[Precheck] concurrent — leaked worker exception: %s: %s",
                    type(r).__name__, r,
                )
                results.append(self._make_skipped_result(
                    {"case_name": "<unknown>"},
                    f"worker_leaked_exception: {type(r).__name__}: {r}",
                ))
            else:
                results.append(r)

        # Sort by case_name for stable, reproducible output (concurrent
        # completion order is nondeterministic).
        results.sort(key=lambda r: r.get("case_name", ""))
        return results

    # ── P5-UiDrift annotation ───────────────────────────────────────────

    def _resolve_override_page_key(
        self, page_name: str, override_keys: set,
    ) -> str:
        """Resolve a case's ``page_name`` to a live_ui_overrides page key.

        DB cases reference pages with EITHER form (both observed in the
        dealforce 2026-09-04 batch): the registry key (``"NewDealPage"``,
        ``"RfpAnalyzerPage"``) or the display/menu label (``"New Deal"``).
        The overrides tables are keyed by the registry form. Resolution
        chain:

          1. Raw match — ``page_name`` IS a registry key.
          2. Menu-label reverse map — ROUTE_TO_MENU (registry key → menu
             label) inverted; a case ``page_name`` that equals a menu label
             resolves to its registry key (``"New Deal"`` →
             ``"NewDealPage"``).
          3. Normalized match — lowercase alphanumeric comparison with the
             ``page``/``view`` suffix stripped (``"new deal"`` ≈
             ``"newdealpage"`` → ``NewDealPage``).

        Returns "" when nothing resolves (caller treats as not_checked).
        """
        if not page_name:
            return ""
        if page_name in override_keys:
            return page_name

        # Strategy 2: menu-label reverse map (route_to_menu.json truth).
        try:
            from semantic_harness._00_config.nav_menu_config import (
                ROUTE_TO_MENU,
            )
            for key, label in (ROUTE_TO_MENU or {}).items():
                if page_name == label and key in override_keys:
                    return key
        except Exception:  # noqa: BLE001 — resolution helper, never raises
            pass

        # Strategy 3: normalized comparison (suffix-insensitive).
        def _norm(s: str) -> str:
            low = "".join(ch for ch in s.lower() if ch.isalnum())
            for suffix in ("page", "view"):
                if low.endswith(suffix) and len(low) > len(suffix):
                    low = low[: -len(suffix)]
            return low

        wanted = _norm(page_name)
        if wanted:
            for key in override_keys:
                if _norm(key) == wanted:
                    return key
        return ""

    def _annotate_ui_drift(
        self, result: Dict[str, Any], case: Dict[str, Any],
    ) -> Dict[str, Any]:
        """P5-UiDrift: stamp ``ui_drift_status`` / ``ui_drift_detail`` on a result.

        Compares each step's IntentHint label against the project's
        live_ui_overrides ``element_remap`` / ``element_remove`` tables (the
        recorded source-vs-live UI drift). A case whose steps reference a
        REMAP key (the source-derived label was renamed live, e.g.
        '+ New Reference' → '＋ New Case') or a REMOVE label (dead element,
        e.g. 'Status') gets ``ui_drift_status='drifted'`` with a
        human-readable diff; other cases on a page WITH recorded overrides
        get 'clean'; cases on pages without overrides knowledge (or when
        overrides can't be loaded) get 'not_checked'.

        Annotation only — NEVER changes the precheck verdict, and any
        failure inside this method degrades to 'not_checked' (non-blocking:
        a overrides-file problem cannot break the precheck stage).

        Spec: MCPPlaywright-Harness-Button-Chain-And-Drift-Spec P5.
        """
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                load_overrides,
            )
            overrides = load_overrides(self.project)
            remap = overrides.get("element_remap") or {}
            remove = overrides.get("element_remove") or {}
        except Exception as exc:  # noqa: BLE001 — annotation must never break precheck
            logger.warning(
                "[P5-UiDrift] load_overrides(%s) failed: %s — marking "
                "not_checked", self.project, exc,
            )
            result["ui_drift_status"] = "not_checked"
            result["ui_drift_detail"] = None
            return result

        page_name = case.get("page_name") or ""
        page_key = self._resolve_override_page_key(
            page_name, set(remap.keys()) | set(remove.keys()),
        )
        page_remap = remap.get(page_key) or {}
        page_remove = set(remove.get(page_key) or [])
        # Element overrides are page-scoped. A page without recorded
        # overrides cannot be judged (NOT the same as clean).
        if not page_remap and not page_remove:
            result["ui_drift_status"] = "not_checked"
            result["ui_drift_detail"] = None
            return result

        drift_notes: List[str] = []
        for idx, step in enumerate(case.get("steps") or [], start=1):
            if idx > self.depth:
                # Only the steps the precheck actually runs are in scope.
                break
            ih = step.get("intent_hint") or {}
            if not isinstance(ih, dict):
                continue
            target = ih.get("target") or {}
            label = ""
            if isinstance(target, dict):
                label = str(target.get("label") or target.get("text") or "").strip()
            if not label:
                continue
            if label in page_remap:
                drift_notes.append(
                    f"step {idx}: '{label}' → '{page_remap[label]}' "
                    f"(renamed in live UI)"
                )
            elif label in page_remove:
                drift_notes.append(
                    f"step {idx}: '{label}' (removed from live UI)"
                )

        if drift_notes:
            result["ui_drift_status"] = "drifted"
            # TestCaseEntity.UiDriftDetail is NVARCHAR(500) — cap defensively.
            result["ui_drift_detail"] = "; ".join(drift_notes)[:500]
        else:
            result["ui_drift_status"] = "clean"
            result["ui_drift_detail"] = None
        return result

    # ── Per-case precheck ──────────────────────────────────────────────

    async def _precheck_one_case(
        self, browser: Any, case: Dict[str, Any],
        *,
        storage_state: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Execute steps 1..N for one case and return the precheck result.

        This is the core precheck logic. For each step:
          1. Build sample_code via the executor (DO NOT reimplement).
          2. Execute sample_code against the page.
          3. If TimeoutError (target not found) → fail with
             ``target_unreachable_from_prior_step_state``.
          4. If other exception → fail with ``step_execution_error: <error>``.
          5. On success → capture side-effect snapshot, continue.

        When a case has fewer than ``self.depth`` steps, runs to the last
        step (no error — not a failure).

        Args:
            browser: Playwright Browser instance.
            case: Case dict.
            storage_state: Per-session storage_state (concurrent mode). When
                None (sequential mode), falls back to the instance-cached
                ``self._storage_state`` set in :meth:`_run_sequential`.
        """
        case_name = case.get("case_name", "<unknown>")
        scenario_id = case.get("scenario_id", "")
        start_url = case.get("start_url") or "/home"
        steps = case.get("steps", []) or []
        # Cap at self.depth (spec: N=4 by default). When case has fewer
        # steps, run to last step (no error).
        steps_to_run = steps[: self.depth]

        # P-SameSource-BuiltinPlaceholders (2026-09-05): resolve builtin
        # placeholders ({timestamp}, {random}, …) ONCE per case — same
        # formats as the runtime's C# BuiltinVariableManager. Resolving
        # in-place on the step dicts covers sample_code building AND
        # StepVariables tracking AND verify intents, so precheck exercises
        # the exact data values the runtime will use.
        _case_builtins = _make_case_builtin_values()
        for _s in steps_to_run:
            _deep_resolve_builtin_placeholders(_s, _case_builtins)

        # CoverageCheck cases (synthesized by scenario_coverage_generator)
        # are designed to exercise LLM fallback at runtime — they use action
        # verbs (drag / retry / free-text verify / etc.) that are NOT in
        # IntentDirect ACTION_BLOCKS. Running IntentDirect precheck on them
        # would always fail (KeyError: action 'drag' not in ACTION_BLOCKS)
        # → RunStatus=Blocked → case never executes → LLM fallback never
        # triggered → defeats the CoverageCheck purpose entirely.
        # Skip precheck for these cases — case_importer imports "skipped"
        # cases with RunStatus=0 (NoRun, NOT Blocked) so they can be
        # executed and reach the LLM fallback path at runtime.
        # Spec: llm-fallback-classifier-rule-resync (Task 6).
        if case.get("is_coverage_check", False):
            logger.info(
                "[P1-Precheck] [BRANCH: coverage_check_skipped] "
                "case_name=%s — is_coverage_check=True, skipping IntentDirect "
                "precheck (designed for LLM fallback, not IntentDirect)",
                case_name,
            )
            return {
                "case_name": case_name,
                "scenario_id": scenario_id,
                "precheck_result": "skipped",
                "precheck_failed_step": None,
                "precheck_failed_reason": (
                    "CoverageCheck case — designed for LLM fallback, "
                    "IntentDirect precheck not applicable"
                ),
                "side_effects": [],
            }

        # Task 3.1 (repair-cases-only-pipeline-drop-gates): registry-only
        # resolution — every depth-capped step's schema-declared identity
        # (menu_path / label / text / title) must resolve against the settled
        # artifacts (element_registry / runtime census / nav_menu) BEFORE any
        # probe. A miss degrades to not_run (rebuild prompt); the old
        # guessed-label live probe is REMOVED, never degraded.
        identity_gate = self._resolve_case_identities(case, steps_to_run)
        if identity_gate is not None:
            return identity_gate

        side_effects: List[Dict[str, Any]] = []
        # P1-Precheck-Login: create context with cached storage_state so the
        # case is pre-authenticated (cookies + localStorage from login).
        # Use the explicitly passed storage_state (concurrent mode, per
        # session) or fall back to the instance-cached one (sequential mode,
        # set in _run_sequential). When both are None (login failed/skipped),
        # a fresh context is created — cases will likely fail at page.goto
        # redirect.
        _ss = storage_state if storage_state is not None else self._storage_state
        # In-context adapter login (executor parity, 2026-09-22): when the DB
        # supplies credentials, authenticate INSIDE this case's context with
        # the executor's login strategy. Some SUTs (flow_tms) never restore a
        # storage_state session on a fresh page load — the SPA always mounts
        # the login route — so an injected state cannot authenticate them
        # (verified 2026-09-22: /tms with vs without the cookie renders the
        # identical login page). The executor never hands a session off: MCP
        # login_to_site logs in inside the case's browser.
        _db_login = self._db_login_ok()
        if _ss and _db_login:
            _ss = None  # in-context login will authenticate this context
        if _ss:
            context = await browser.new_context(storage_state=_ss)
        else:
            context = await browser.new_context()
        page = await context.new_page()
        _login_landing_url = ""
        if _db_login:
            try:
                from semantic_harness._12_runtime_probe.harness_login import (
                    login_page,
                )
                if await login_page(page, self.project):
                    logger.info(
                        "[Precheck] case=%s — in-context adapter login OK",
                        case_name,
                    )
                    # P-LoginLandingStartUrl (2026-09-23): remember the SUT's
                    # natural landing page (login strategy's final URL). Cases
                    # without an explicit start_url must execute HERE — the
                    # same session state the runtime has after login_to_site —
                    # not on a hard-coded /home shell that may not even carry
                    # the app's nav (flow_tms probe: /home has zero menu
                    # elements, so menu-path navigation is impossible there).
                    _login_landing_url = page.url
                else:
                    logger.warning(
                        "[Precheck] case=%s — in-context adapter login "
                        "failed; steps may fail at page.goto redirect",
                        case_name,
                    )
            except Exception as e:
                logger.warning(
                    "[Precheck] case=%s — in-context adapter login error: %s",
                    case_name, e,
                )
        # Stash browser/context/playwright on page for the exec environment
        # (mirrors playwright_manager's loc setup).
        page._browser = browser
        page._context = context
        try:
            # M3: Modal cleanup — remove leftover modals/drawers/toasts from
            # the previous case before navigating to this case's start_url.
            # Best-effort: a failure here must NOT block the case.
            try:
                _removed = await page.evaluate(
                    "(() => { const els = document.querySelectorAll("
                    "'.modal, .ant-modal, .ant-drawer, .ant-message'); "
                    "const n = els.length; els.forEach(m => m.remove()); "
                    "return n; })()"
                )
                if _removed:
                    logger.info(
                        "[Precheck-ModalCleanup] case=%s removed=%d",
                        case_name, _removed,
                    )
            except Exception:
                pass
            # Navigate to start_url (spec §1: unconditional page.goto before step 1).
            # Use base_url + start_url if start_url is relative.
            # P-LoginLandingStartUrl (2026-09-23): when the case declares no
            # start_url, the login landing page IS the correct neutral state
            # (runtime parity with post-login_to_site sessions) — prefer it
            # over the /home fallback, which for flow_tms is a foreign shell
            # without the TMS sidebar.
            if not case.get("start_url") and _login_landing_url:
                goto_url = _login_landing_url
            else:
                goto_url = self._resolve_goto_url(start_url)
            try:
                # P-Fix-PrecheckSpaGoto (2026-09-02): SPAs keep background
                # network sockets open forever, so wait_until="networkidle"
                # times out 30s on apps like DealForce and wrongly drops
                # cases as "step_execution_error: page.goto failed" (run7:
                # 17 cases dropped). domcontentloaded is the same policy the
                # executor templates use for SPA navigation.
                # P-Fix-PrecheckTransientRetry (2026-09-05): +1 retry for
                # transient network blips (14 cases wrongly Blocked on
                # goto timeout in the 16:09 run).
                await self._goto_with_retry(page, goto_url)
            except Exception as e:
                # Navigation failure = step 1 unreachable (page didn't load).
                return self._make_failed_result(
                    case, 1,
                    f"step_execution_error: page.goto failed: {type(e).__name__}: {e}",
                    side_effects,
                )

            # P-TargetPageNav (Task 2 SubTask 2.5): navigate to case's target
            # page URL before executing steps.
            #
            # Problem this fixes: precheck_results.json shows ALL cases have
            # side_effect URL = /login, meaning the precheck executes on the
            # login page (never reaches the target page). The start_url
            # defaults to "/home" for cases where the first step is NOT
            # navigate (per _derive_start_url rule 2/3). For these cases, the
            # precheck navigates to /home and then tries to execute steps
            # that need the case's target page (e.g. /library). Without this
            # navigation, the steps execute on /home (or /login if auth
            # failed), causing false-positive "passed" results.
            #
            # Fix: if the first step is NOT navigate, look up the case's
            # target page URL from case.page_name via ROUTE_TO_URL (or from
            # the first step's intent_hint.resolved_url), and navigate to it
            # before executing steps. For cases where the first step IS
            # navigate, skip pre-navigation — the navigate step itself will
            # change the URL (executing it is the verification).
            #
            # Auth-redirect detection: after navigation (start_url OR target
            # page), if the URL still contains "/login", the storage_state is
            # missing/expired and the frontend redirects to /login. Mark as
            # "skipped" (environment issue, NOT case issue) to prevent the
            # false-positive "passed" verdict when nothing actually worked.
            first_step = steps_to_run[0] if steps_to_run else None
            first_step_action = ""
            if first_step:
                ih = first_step.get("intent_hint") or {}
                if isinstance(ih, dict):
                    first_step_action = ih.get("action", "") or ""

            if first_step and first_step_action.lower() != "navigate":
                target_page_url = self._resolve_target_page_url(case, first_step)
                if target_page_url:
                    try:
                        target_goto_url = self._resolve_goto_url(target_page_url)
                        logger.info(
                            "[Precheck] pre-navigating to target page URL '%s' "
                            "(case='%s', page_name='%s', start_url='%s', "
                            "first_step_action='%s')",
                            target_goto_url, case_name,
                            case.get("page_name", ""), start_url,
                            first_step_action,
                        )
                        # P-Fix-PrecheckSpaGoto (2026-09-02): same SPA
                        # networkidle policy fix as the start_url goto above.
                        # P-Fix-PrecheckTransientRetry (2026-09-05): +1 retry.
                        await self._goto_with_retry(page, target_goto_url)
                    except Exception as e:
                        return self._make_failed_result(
                            case, 1,
                            f"step_execution_error: target page navigation "
                            f"failed: {type(e).__name__}: {e}",
                            side_effects,
                        )

            # P-AuthRedirectDetect: after navigation, check if URL still
            # contains "/login". This indicates the storage_state is missing
            # or expired, and the frontend redirects to /login regardless of
            # the requested URL. Mark as "skipped" (environment issue) so the
            # case is NOT false-positive "passed".
            try:
                current_url = page.url or ""
            except Exception:
                current_url = ""
            if current_url and "/login" in current_url.lower():
                logger.warning(
                    "[Precheck] case '%s' redirected to /login (URL=%s) — "
                    "storage_state missing/expired; marking skipped to "
                    "prevent false-positive 'passed' verdict",
                    case_name, current_url,
                )
                return self._make_skipped_result(
                    case,
                    "auth_redirect_to_login (storage_state missing or expired)",
                )

            if not steps_to_run:
                # No steps to run (empty case) — treat as passed.
                return self._make_passed_result(case, side_effects)

            # S5f-F1: per-case StepVariables accumulation — record each
            # fill/select step's label→value so subsequent verify steps
            # resolve degenerate value assertions exactly like the runtime
            # StepVariables capture (verify_dispatch.
            # _resolve_label_degenerate_expected).
            step_variables: Dict[str, Any] = {}
            for step_idx, step in enumerate(steps_to_run, 1):
                _track_step_variable(step, step_variables)
                # Build sample_code via the executor (verify steps route
                # through the VerifyEngine inside the default builder).
                try:
                    sample_code = self.build_step_sample_code(
                        step, step_variables,
                    )
                except TypeError:
                    # Test-injected 1-arg doubles (legacy hook contract).
                    # P-Fix-PrecheckBuildFailureScope (2026-09-21): the 1-arg
                    # retry must stay INSIDE the try — a KeyError raised by
                    # the fallback call was previously uncaught by the sibling
                    # `except Exception` (sibling handlers don't chain), so
                    # build failures leaked to the case-level handler and
                    # were misclassified as "skipped" (browser-crash bucket)
                    # instead of "failed: step_execution_error".
                    try:
                        sample_code = self.build_step_sample_code(step)
                    except Exception as e:
                        return self._make_failed_result(
                            case, step_idx,
                            f"step_execution_error: build_sample_code failed: "
                            f"{type(e).__name__}: {e}",
                            side_effects,
                        )
                except Exception as e:
                    return self._make_failed_result(
                        case, step_idx,
                        f"step_execution_error: build_sample_code failed: "
                        f"{type(e).__name__}: {e}",
                        side_effects,
                    )

                # Execute the step.
                success, error_msg, error_kind = await self.execute_step(
                    page, sample_code, timeout_sec=self.per_case_timeout_sec,
                )

                if not success:
                    reason = self._classify_error(error_kind, error_msg)
                    return self._make_failed_result(
                        case, step_idx, reason, side_effects,
                    )

                # Step succeeded — capture side-effect snapshot.
                snap = await self.capture_side_effect(page)
                snap["step_no"] = step_idx
                side_effects.append(snap)

            # All steps succeeded.
            return self._make_passed_result(case, side_effects)
        finally:
            try:
                await context.close()
            except Exception:
                pass

    # ── Error classification ───────────────────────────────────────────

    @staticmethod
    def _classify_error(error_kind: Optional[str], error_msg: str) -> str:
        """Classify a step-execution error into a precheck_failed_reason.

        - ``target_unreachable`` → ``target_unreachable_from_prior_step_state``
          (Playwright TimeoutError: element not found on the page state
          produced by the prior step).
        - ``timeout`` → ``step_execution_error: Step execution timed out``
          (asyncio.TimeoutError: step took too long — distinct from
          Playwright TimeoutError which is element-not-found).
        - ``step_failed_status`` → ``step_failed_status: <error>`` (executor
          returned JSON status='failed' — the element/step target is absent
          from the live page; see P-Fix-PrecheckReturnValue).
        - ``step_execution_error`` → ``step_execution_error: <error>``
          (any other exception).
        - None / unknown → ``step_execution_error: <error>`` (defensive).
        """
        if error_kind == "target_unreachable":
            return _REASON_TARGET_UNREACHABLE
        if error_kind == "timeout":
            return "step_execution_error: Step execution timed out"
        if error_kind == "step_failed_status":
            return f"step_failed_status: {error_msg}"
        return f"step_execution_error: {error_msg}"

    # ── Result builders ────────────────────────────────────────────────

    @staticmethod
    def _make_passed_result(
        case: Dict[str, Any], side_effects: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {
            "case_name": case.get("case_name", "<unknown>"),
            "scenario_id": case.get("scenario_id", ""),
            "page_name": case.get("page_name", ""),
            "precheck_result": "passed",
            "precheck_failed_step": None,
            "precheck_failed_reason": None,
            "side_effects": side_effects,
            "steps_executed": len(side_effects),
        }

    @staticmethod
    def _make_failed_result(
        case: Dict[str, Any], step: int, reason: str,
        side_effects: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        return {
            "case_name": case.get("case_name", "<unknown>"),
            "scenario_id": case.get("scenario_id", ""),
            "page_name": case.get("page_name", ""),
            "precheck_result": "failed",
            "precheck_failed_step": step,
            "precheck_failed_reason": reason,
            # P-RootCauseClassification: 'environment' | 'element' | 'semantic'.
            # Task 3.4 (repair-cases-only-pipeline-drop-gates): layered
            # attribution — nav-family failures (menu-path / nav-target) AND
            # step-1 element failures attribute to the nav family (probe
            # mismatch — the page never rendered), NOT element; step>1 element
            # failures keep root_cause='element' and repair separately.
            "root_cause": classify_attribution(reason, step),
            # Fine-grained category (menu_path/nav_target/element/…) for
            # replay splits; root_cause is the coarse repair dimension.
            "failure_category": classify_failure_category(reason),
            "side_effects": side_effects,
            "steps_executed": len(side_effects),
        }

    @staticmethod
    def _make_skipped_result(
        case: Dict[str, Any], reason: str,
    ) -> Dict[str, Any]:
        return {
            "case_name": case.get("case_name", "<unknown>"),
            "scenario_id": case.get("scenario_id", ""),
            "page_name": case.get("page_name", ""),
            "precheck_result": "skipped",
            "precheck_failed_step": None,
            "precheck_failed_reason": reason,
            "side_effects": [],
            "steps_executed": 0,
        }

    @staticmethod
    def _make_not_run_result(
        case: Dict[str, Any], reason: str, detail: str,
    ) -> Dict[str, Any]:
        """Task 3.1/3.2/3.3: build an advisory not_run result row.

        ``reason`` must be a canonical NOT_RUN_REASONS member (single enum
        source — spec "not_run 原因枚举统一", imported from
        ontology_freshness_audit). not_run means the case was NOT probed and
        is NOT judged failed — the pipeline imports it normally.
        """
        if reason not in NOT_RUN_REASONS:
            raise ValueError(
                f"invalid not_run reason {reason!r}; must be one of "
                f"{sorted(NOT_RUN_REASONS)}"
            )
        return {
            "case_name": case.get("case_name", "<unknown>"),
            "scenario_id": case.get("scenario_id", ""),
            "page_name": case.get("page_name", ""),
            "precheck_result": "not_run",
            "precheck_failed_step": None,
            "precheck_failed_reason": detail,
            "not_run_reason": reason,
            "side_effects": [],
            "steps_executed": 0,
        }

    # ── Output ─────────────────────────────────────────────────────────

    def _build_repair_entries(
        self, results: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Task 3.3/3.4: repair-queue entries embedded in the result payload.

        The environment-level entry (login smoke) comes FIRST when a stage
        gate tripped; per-failed nav/element entries follow. Nav-family
        suggested_fix puts the OPS action FIRST (provide SUT credentials)
        with case/registry fixes second; element failures carry a registry-
        fix suggestion. root_cause stays the coarse attribution dimension so
        the repair-queue collector can key on it.
        """
        entries: List[Dict[str, Any]] = []
        stage = getattr(self, "_stage_not_run", None) or {}
        entries.extend(stage.get("repair_entries", []) or [])
        for r in results:
            if r.get("precheck_result") != "failed":
                continue
            rc = r.get("root_cause", "")
            if rc not in (ROOT_CAUSE_NAV, ROOT_CAUSE_NAV_TARGET,
                          ROOT_CAUSE_ELEMENT):
                continue
            project = getattr(self, "project", "") or ""
            case_fix = (
                f"Rebuild the source-driven artifacts for project '{project}' "
                f"(element_registry / runtime_dom_inventory / nav_menu) and "
                f"re-import case '{r.get('case_name', '<unknown>')}'"
            )
            if rc in (ROOT_CAUSE_NAV, ROOT_CAUSE_NAV_TARGET):
                suggested = (
                    f"FIRST: provide {project} SUT login credentials "
                    f"(dual-entry breakpoint #11 OPS GAP: platform realm != "
                    f"SUT realm) so authenticated probes reach the real menu "
                    f"tree; THEN: {case_fix}"
                )
            else:
                suggested = case_fix
            entries.append({
                "case_id": r.get("case_name"),
                "step_no": r.get("precheck_failed_step"),
                "root_cause": rc,
                "stage": "precheck",
                "environment_level": False,
                "evidence": {
                    "probe": "registry_only_precheck",
                    "expected": (
                        "declared identity resolves in settled artifacts and "
                        "the authenticated probe renders it"
                    ),
                    "actual": str(r.get("precheck_failed_reason", ""))[:500],
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                "suggested_fix": suggested,
                "fixable": "requires_source_driven",
            })
        return entries

    def _write_results(self, results: List[Dict[str, Any]]) -> None:
        """Write precheck_results.json to notes/{project}/harness/."""
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            path = self.output_dir / "precheck_results.json"
            # P-Fix-PrecheckSameSource (2026-09-05): stamp the verify-template
            # fingerprint so the pipeline's --from-stage gate can detect that
            # these verdicts were produced by a DIFFERENT template than the
            # one on disk now (precheck truthfulness = 初心一致性). Missing
            # fingerprint ("") → legacy consumers just see no field match and
            # the gate degrades to a warning.
            try:
                from src.mcp_server.verify_engine.template_fingerprint import (
                    get_verify_template_fingerprint,
                )
                _fp = get_verify_template_fingerprint()
            except Exception as _fp_exc:  # noqa: BLE001 — stamping is advisory
                logger.debug("[Precheck] fingerprint unavailable: %s", _fp_exc)
                _fp = ""
            stage_not_run = getattr(self, "_stage_not_run", None) or {}
            payload = {
                "project": self.project,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "depth": self.depth,
                "verify_template_fingerprint": _fp,
                "total": len(results),
                "summary": self._summary_counts(results),
                # Task 3.2/3.3 whole-stage not_run contract:
                # {"not_run": true, "not_run_reason": "auth_unavailable" |
                # "registry_drift" | …} when a stage gate tripped;
                # False/None on a normal pass.
                "not_run": bool(stage_not_run),
                "not_run_reason": stage_not_run.get("not_run_reason"),
                # Task 3.3: the ONE environment-level repair entry (stage
                # degraded) + Task 3.4 per-failed nav/element entries.
                "repair_entries": self._build_repair_entries(results),
                # Task 3.3: the single login smoke probe's evidence.
                "login_smoke": getattr(self, "_login_smoke_evidence", None),
                "results": results,
            }
            path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False, default=str),
                encoding="utf-8",
            )
            logger.info("[Precheck] wrote %s (%d cases)", path, len(results))
        except Exception as e:
            # Non-fatal: the in-memory results are still returned to the
            # caller (the pipeline). Missing file → case_importer treats
            # all cases as "not_run" (legacy behavior).
            logger.error(
                "[Precheck] failed to write precheck_results.json: %s — "
                "case_importer will treat all cases as not_run (legacy)", e,
            )

    @staticmethod
    def _summary_counts(results: List[Dict[str, Any]]) -> Dict[str, int]:
        counts = {k: 0 for k in _VALID_RESULTS}
        for r in results:
            status = r.get("precheck_result", "not_run")
            if status not in counts:
                status = "not_run"
            counts[status] += 1
        return counts

    @staticmethod
    def _log_summary(results: List[Dict[str, Any]]) -> None:
        counts = RuntimeExecutabilityPrecheck._summary_counts(results)
        logger.info(
            "[Precheck] complete: total=%d passed=%d failed=%d skipped=%d "
            "not_run=%d",
            len(results), counts["passed"], counts["failed"],
            counts["skipped"], counts.get("not_run", 0),
        )
        # P-Fix-CircuitBreaker (2026-08-23): after precheck completes, run
        # high-level failure-pattern analysis. When >50% cases fail with the
        # same error pattern (>60% share), the root cause is almost always
        # upstream (generation layer), not case-specific. Emit a rewind alert
        # so the engineer stops debugging at execution layer.
        # Spec: circuit_breaker.py
        #
        # P-Fix-CircuitBreakerCapture (2026-08-23): the previous code called
        # analyze_results() but DISCARDED the return value — the verdict was
        # silently lost, so the pipeline report never contained a
        # circuit_breaker section. This made it impossible to tell whether
        # the breaker analyzed the results or not, and engineers wasted time
        # debugging at execution layer when the root cause was upstream.
        # Fix: capture the verdict, log it prominently, and store it on the
        # results list so the pipeline report writer can include it.
        try:
            from semantic_harness._00_common.circuit_breaker import analyze_results
            _cb_verdict = analyze_results(
                results,
                min_total=20,
                fail_rate_threshold=0.50,
                top1_share_threshold=0.60,
                error_field="error",
                result_field="precheck_result",
                failed_values=["failed", "error"],
            )
            if _cb_verdict and _cb_verdict.triggered:
                logger.error(
                    "[CircuitBreaker] TRIGGERED — fail_rate=%.1f%% (%d/%d), "
                    "top1_pattern=%r share=%.1f%%, suggested_stage=%s. "
                    "Root cause is likely UPSTREAM (generation layer), not "
                    "case-specific. Stop debugging at execution layer.",
                    _cb_verdict.fail_rate * 100,
                    _cb_verdict.failed_cases,
                    _cb_verdict.total_cases,
                    _cb_verdict.top1_pattern[:80],
                    _cb_verdict.top1_share * 100,
                    _cb_verdict.suggested_stage or "none",
                )
            elif _cb_verdict and _cb_verdict.failed_cases > 0:
                logger.info(
                    "[CircuitBreaker] not triggered — fail_rate=%.1f%% (%d/%d), "
                    "top1_share=%.1f%%. Failures are case-specific.",
                    _cb_verdict.fail_rate * 100,
                    _cb_verdict.failed_cases,
                    _cb_verdict.total_cases,
                    _cb_verdict.top1_share * 100,
                )
            # Store verdict on results for pipeline report writer
            # (pipeline_run_report.py reads results[0].circuit_breaker_verdict)
            if _cb_verdict:
                for r in results:
                    r["circuit_breaker_verdict"] = {
                        "triggered": _cb_verdict.triggered,
                        "total_cases": _cb_verdict.total_cases,
                        "failed_cases": _cb_verdict.failed_cases,
                        "fail_rate": _cb_verdict.fail_rate,
                        "top1_pattern": _cb_verdict.top1_pattern,
                        "top1_share": _cb_verdict.top1_share,
                        "suggested_stage": _cb_verdict.suggested_stage,
                        "rewind_action": _cb_verdict.rewind_action,
                    }
        except Exception as cb_err:
            logger.debug(
                "[CircuitBreaker] analysis skipped: %s", cb_err,
            )

    # ── Browser lifecycle helpers ──────────────────────────────────────

    async def _safe_launch_browser(self) -> Tuple[Any, Any]:
        """Launch browser, returning (browser, playwright) or (None, None) on failure."""
        try:
            return await self.launch_browser()
        except ImportError as e:
            logger.error(
                "[Precheck] Playwright not installed: %s — install with "
                "`pip install playwright && playwright install chromium`", e,
            )
            return None, None
        except Exception as e:
            logger.exception("[Precheck] browser launch failed: %s", e)
            return None, None

    @staticmethod
    def _browser_alive(browser: Any) -> bool:
        """Check if a browser is still alive (not closed/crashed)."""
        if browser is None:
            return False
        try:
            # Playwright Browser.is_connected() returns False after crash/close.
            return bool(browser.is_connected())
        except Exception:
            return False

    @staticmethod
    def _is_browser_crash_error(exc: BaseException, browser: Any) -> bool:
        """Check if an exception indicates a browser crash (not a case failure).

        Detects Playwright browser-crash exceptions:
        - ``TargetClosedError`` (target page/context/browser closed)
        - ``playwright._impl._api_types.Error`` when the browser is no
          longer connected (e.g. "Target page, context or browser has
          been closed").

        Returns False for Playwright ``TimeoutError`` (element-not-found)
        and non-Playwright exceptions — those are case/harness issues, not
        browser crashes. The ``_browser_alive`` check distinguishes a real
        crash (browser dead) from a transient Playwright error (browser
        still alive).

        Args:
            exc: The exception caught in the case-execution try/except.
            browser: The browser instance used for the case (may be dead).

        Returns:
            True if the exception is a browser crash; False otherwise.
        """
        # Lazy import — Playwright may not be installed (unit tests mock
        # the browser, and _safe_launch_browser catches ImportError).
        try:
            from playwright._impl._api_types import Error as PWError
            from playwright._impl._api_types import TargetClosedError
        except ImportError:
            return False
        # TargetClosedError is always a browser/target crash.
        if isinstance(exc, TargetClosedError):
            return True
        # Other Playwright errors: treat as crash only when the browser is
        # no longer connected. (TimeoutError is a subclass of Error but
        # indicates element-not-found, NOT a crash — the browser is still
        # alive in that case.)
        if isinstance(exc, PWError) and not RuntimeExecutabilityPrecheck._browser_alive(browser):
            return True
        return False

    @staticmethod
    async def _safe_close_browser(browser: Any, pw: Any) -> None:
        """Best-effort browser + playwright shutdown (never raises)."""
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                pass
        if pw is not None:
            try:
                await pw.stop()
            except Exception:
                pass

    # ── URL resolution ─────────────────────────────────────────────────

    def _resolve_goto_url(self, start_url: str) -> str:
        """Resolve a (possibly relative) start_url to an absolute URL.

        Tries the project's ``dashboard_url`` / ``login_url`` from config as
        a base. Falls back to ``start_url`` as-is when no base can be resolved
        (the caller may have passed an absolute URL).

        P-Precheck-QueryRelativeUrl (DealForce 2026-09-01): apps using
        query-param routing (e.g. ``?view=historical``) previously produced
        malformed URLs like ``...?view=dashboard/?view=historical`` (base
        query + relative query concatenated). The server then redirected to
        an unexpected page and the auth check misreported
        "auth_redirect_to_login". For a pure-query start_url, strip the
        base's own query before appending.
        """
        if not start_url:
            start_url = "/home"
        if start_url.startswith(("http://", "https://")):
            return start_url
        # Try to resolve a base URL from the project config.
        base = self._project_base_url()
        if base:
            from urllib.parse import urlsplit, urlunsplit
            parts = urlsplit(base)
            # Pure-query relative URL (query-param routing): keep scheme +
            # host + path from base, REPLACE the query with start_url's.
            if start_url.startswith("?"):
                return urlunsplit(
                    (parts.scheme, parts.netloc, parts.path, "", "")) + start_url
            # Join base + start_url (handle leading slash).
            if start_url.startswith("/"):
                # Strip path from base, keep scheme + host.
                return urlunsplit((parts.scheme, parts.netloc, start_url, "", ""))
            return f"{base.rstrip('/')}/{start_url}"
        return start_url

    def _project_base_url(self) -> str:
        """Load the project's dashboard_url (or login_url) from config.yaml."""
        try:
            from semantic_harness._00_config.project_config import ProjectConfig
            cfg = ProjectConfig.load(self.project)
            return cfg.dashboard_url or cfg.login_url or ""
        except Exception:
            return ""

    # P-Fix-PrecheckTransientRetry (2026-09-05): transient network/SPA blips
    # (proxy cold-start, DNS hiccup) were permanently BLOCKING otherwise-
    # healthy cases: the 2026-09-05 16:09 dealforce precheck Blocked 14 cases
    # purely on "page.goto failed: TimeoutError" while the same pages loaded
    # fine seconds later in neighboring cases. One retry after a short settle
    # converts a transient blip into a pass and only hard-fails genuine
    # outages (root-cause fix, not symptom hiding — the retry is logged).
    async def _goto_with_retry(
        self, page: Any, url: str, *, timeout_ms: int = 30_000, retries: int = 1,
    ) -> None:
        """page.goto with domcontentloaded + retry on transient failure.

        Mirrors the P-Fix-PrecheckSpaGoto navigation policy (domcontentloaded
        for SPAs). Re-raises the last exception when all attempts fail — the
        caller converts it to a failed precheck result as before.
        """
        last_exc: Optional[BaseException] = None
        for attempt in range(retries + 1):
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                if attempt > 0:
                    logger.info(
                        "[Precheck-Retry] page.goto '%s' succeeded on attempt %d",
                        url, attempt + 1,
                    )
                return
            except Exception as e:  # noqa: BLE001 — re-raised below
                last_exc = e
                if attempt < retries:
                    logger.warning(
                        "[Precheck-Retry] page.goto '%s' failed (%s: %.120s) — "
                        "retrying after settle",
                        url, type(e).__name__, str(e),
                    )
                    await asyncio.sleep(1.5)
        assert last_exc is not None
        raise last_exc

    def _resolve_target_page_url(
        self, case: Dict[str, Any], first_step: Optional[Dict[str, Any]] = None,
    ) -> Optional[str]:
        """Resolve the case's target page URL (Task 2 SubTask 2.5).

        Used to pre-navigate to the case's target page before executing
        steps, when the first step is NOT a navigate action. Without this,
        cases whose first step is click/fill/verify execute on /home (or
        /login if auth failed) instead of the case's target page (e.g.
        /library), causing false-positive "passed" results.

        Priority chain:
          (1) case.page_name via ROUTE_TO_URL lookup (e.g. "Library" →
              "/library"). ROUTE_TO_URL is the canonical mapping from
              route_inventory page_name to URL path segment, maintained
              in nav_menu_config.py.
          (2) first step's intent_hint.resolved_url (or
              intent_hint.target.resolved_url). The harness resolver stage
              may inject resolved_url for navigate steps; for non-navigate
              steps, resolved_url indicates the page where the action runs.

        Returns None when no target URL can be resolved — caller falls
        back to the existing start_url navigation only.
        """
        # Priority 1: case.page_name via ROUTE_TO_URL
        page_name = case.get("page_name", "") or ""
        if page_name:
            try:
                from semantic_harness._00_config.nav_menu_config import ROUTE_TO_URL
                url = ROUTE_TO_URL.get(page_name)
                if url:
                    return url
            except Exception as e:
                logger.debug(
                    "[Precheck] _resolve_target_page_url: ROUTE_TO_URL lookup "
                    "failed (page_name='%s'): %s", page_name, e,
                )

        # Priority 2: first step's intent_hint.resolved_url
        if first_step:
            ih = first_step.get("intent_hint") or {}
            if isinstance(ih, dict):
                resolved_url = ih.get("resolved_url")
                if not resolved_url:
                    target_obj = ih.get("target")
                    if isinstance(target_obj, dict):
                        resolved_url = target_obj.get("resolved_url")
                if resolved_url and isinstance(resolved_url, str):
                    return resolved_url

        return None


# ── CLI entry point (for C# RerunPrecheckFailed API invocation) ──────────────


def cli() -> int:
    """Command-line entry point for re-running the precheck from C#.

    The C# ``POST /TestCase/RerunPrecheckFailed`` endpoint writes the cases to
    re-check to a temp JSON file, then invokes::

        python -m semantic_harness._80_precheck.runtime_executability_precheck \
            --project <name> --input <cases.json> [--headed]

    The input JSON file format::
        {
            "project": "testing_coworker",
            "cases": [
                {
                    "case_name": "TC-001 Create Entity",
                    "start_url": "/home",
                    "steps": [{"action": "...", "intent_hint": {...}}, ...],
                    "scenario_id": "P1",
                    "page_name": "TestCasePage"
                },
                ...
            ]
        }

    Output: the precheck writes ``notes/{project}/harness/precheck_results.json``
    (via ``_write_results``). A one-line summary JSON is also printed to stdout
    so the C# caller can parse it without re-reading the file::

        {"status": "ok", "total": 5, "passed": 3, "failed": 1, "skipped": 1, "results_file": "..."}

    On error, prints ``{"status": "error", "message": "..."}`` and exits 1.

    Returns:
        0 on success, 1 on error.
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Runtime executability precheck (P1 — re-run from C# API)",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project slug (e.g. 'testing_coworker')",
    )
    parser.add_argument(
        "--input", required=True,
        help="Path to JSON file containing cases to re-check",
    )
    parser.add_argument(
        "--headed", action="store_true", default=False,
        help="Run browser in headed mode (for debugging)",
    )
    parser.add_argument(
        "--case-timeout", type=int, default=PER_CASE_TIMEOUT_SEC,
        help="Per-case hard timeout in seconds (default: 60). Remote SUTs "
             "with slow login + menu navigation may legitimately need more.",
    )
    args = parser.parse_args()

    try:
        input_path = Path(args.input).resolve()
        if not input_path.exists():
            print(json.dumps({
                "status": "error",
                "message": f"Input file not found: {input_path}",
            }))
            return 1

        # Use utf-8-sig to transparently strip a UTF-8 BOM if present. The .NET
        # backend (PrecheckRerunBLL) now writes UTF-8 without BOM, but older
        # input files or other callers may still emit one — json.load() rejects
        # BOM with "Unexpected UTF-8 BOM (decode using utf-8-sig)". utf-8-sig
        # handles both BOM and non-BOM UTF-8 transparently on read.
        payload = json.loads(input_path.read_text(encoding="utf-8-sig"))
        cases = payload.get("cases", []) if isinstance(payload, dict) else payload
        if not isinstance(cases, list):
            print(json.dumps({
                "status": "error",
                "message": "Input JSON must contain a 'cases' list",
            }))
            return 1

        if not cases:
            # Nothing to re-check — write empty results + return success.
            precheck = RuntimeExecutabilityPrecheck(project=args.project)
            precheck._write_results([])
            print(json.dumps({
                "status": "ok", "total": 0, "passed": 0,
                "failed": 0, "skipped": 0,
                "results_file": str(precheck.output_dir / "precheck_results.json"),
            }))
            return 0

        # When headed mode is requested, override the default launch_browser hook
        # to pass headless=False.
        launch_fn = None
        if args.headed:
            async def _headed_launch():
                from playwright.async_api import async_playwright
                pw = await async_playwright().start()
                browser = await pw.chromium.launch(headless=False)
                return browser, pw
            launch_fn = _headed_launch

        precheck = RuntimeExecutabilityPrecheck(
            project=args.project,
            launch_browser=launch_fn,
            per_case_timeout_sec=args.case_timeout,
        )
        results = asyncio.run(precheck.run(cases))

        counts = precheck._summary_counts(results)
        results_file = str(precheck.output_dir / "precheck_results.json")
        print(json.dumps({
            "status": "ok",
            "total": len(results),
            "passed": counts["passed"],
            "failed": counts["failed"],
            "skipped": counts["skipped"],
            "results_file": results_file,
        }))
        return 0
    except Exception as e:
        # Never let the CLI crash with a traceback — C# parses stdout.
        print(json.dumps({
            "status": "error",
            "message": f"{type(e).__name__}: {e}",
        }))
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(cli())
