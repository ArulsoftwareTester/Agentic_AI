"""Reference row-destiny probe — qualify WHERE a created Reference row goes.

Spec: eliminate-p0-root-causes-61e5e391 Task 11 (R3-a, triage cluster 1: 34
Reference-Create cases failing ``table_verify_no_rows`` — the existence
fallback triggered but the token was not in the page text). Before fixing the
fallback (Task 12) we need a three-way qualification backed by evidence, not
guesses: create a Reference record with a UNIQUE token name and decide why the
row is (or is not) found afterwards.

Verdicts (exactly one, evidence-backed):

  - ``creation_not_persisted``           — the POST failed, or the token is
    absent from the POST response body → backend problem (Task 12 branch:
    report a product defect, do NOT paper over with a test-side fallback).
  - ``list_state_reset``                 — token visible in the list DOM right
    after create but LOST after an explicit reload → the SPA list state was
    reset (refetch raced / cache invalidated then dropped).
  - ``creation_not_reflected_after_refresh`` — token in the POST response body
    but NOT in the list DOM after reload → front-end list/cache issue (Task 12
    branch: executor must reload/re-navigate before the fallback scan).
  - ``probe_could_not_reproduce``        — token visible before AND after
    reload → the batch failure did not reproduce under the probe (record the
    evidence anyway — token shape / timing may differ from the harness flow).

Evidence captured per run:
  (a) the create POST response status + body (response listener — any POST to
      ``/api/v1/knowledge/references``, label-agnostic);
  (b) list-page DOM snapshot right after create (card/row count + token
      search scoped to row/card containers and in ``main`` inner_text), taken
      AFTER a 5s settle so a transient creation toast cannot be counted as
      the row;
  (c) the same snapshot after an explicit ``page.reload()`` + settle;
  (d) persistence check: in-page authenticated ``GET
      /api/v1/knowledge/references`` (no DB helper exists for the DealForce
      app's own datastore — the harness DB does not hold app rows — so the
      API GET is the persistence oracle).

Structure tolerance (live-confirmed 2026-09-08): the deployed Reference
Library is the Knowledge Hub ('Catalog' / 'Access Requests' tabs) whose create
button is '＋ New Case' — NOT the source repo's '+ New Reference' /
'New Reference Project' modal / 'Save Reference'. Button labels are therefore
discovered generically (candidates + in-modal Save/Create/Submit regex) and
recorded as evidence.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.ref_row_destiny_probe
    python -m semantic_harness._12_runtime_probe.ref_row_destiny_probe `
        --project dealforce --keep-token

Exit codes: 0 probe ran (verdict in the JSON); 2 app not reachable (30s
connectivity check); 3 auth could not be established; 1 probe error.

Output: ``notes/dealforce/harness/_ref_row_destiny_probe_result.json``.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("ref_row_destiny")

CONNECTIVITY_TIMEOUT_SEC = 30
POST_WAIT_SEC = 20
# Toast guard: creation toasts auto-dismiss in ~3s — scan only after this.
POST_SETTLE_MS = 5000
RELOAD_SETTLE_MS = 2500

# Create-button label candidates (deployed Knowledge Hub first, then the
# source-repo labels — the deployed build is the truth).
_CREATE_BUTTON_CANDIDATES = (
    "New Case",            # matches '＋ New Case' (fullwidth plus)
    "+ New Reference",
    "New Reference",
    "＋ New",
    "+ New",
)

# Row/card container candidates for the list snapshot (first non-zero wins).
_ROW_SELECTOR_CANDIDATES = (
    "div.grid.gap-4 > div.rounded-xl.border",
    "div.rounded-xl.border.bg-white.p-5",
    "div.grid > div.rounded-xl.border",
    "main .grid > div",
    "tbody tr",
)


def _repo_root() -> Path:
    """CMP repo root (scripts/semantic_harness/_12_runtime_probe → ×3 up)."""
    return Path(__file__).resolve().parents[3]


def _auth_storage_state(project: str) -> Optional[Path]:
    """Resolve saved SSO storage state: harness session first, then the
    operator's saved ``dealforceauth_*.json`` (newest wins)."""
    try:
        from semantic_harness._00_config.project_config import ProjectConfig

        output_dir = ProjectConfig.load(project).output_dir
        candidate = _repo_root() / output_dir / "storage_state.json"
        if candidate.is_file():
            return candidate
    except Exception as exc:  # noqa: BLE001 — config problems are non-fatal
        logger.warning("[RefDestiny] project config load failed: %s", exc)

    cookie_dir = (
        _repo_root() / "src" / "playwright_server" / "login"
        / "dealforceauth_cookie"
    )
    if cookie_dir.is_dir():
        candidates = sorted(
            cookie_dir.glob("dealforceauth_*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if candidates:
            return candidates[0]
    return None


def _base_url(project: str) -> str:
    """App base URL from the project config (dashboard_url, query stripped)."""
    from semantic_harness._00_config.project_config import ProjectConfig

    cfg = ProjectConfig.load(project)
    url = (cfg.dashboard_url or cfg.login_url).strip()
    base = url.split("?")[0].rstrip("/")
    for marker in ("/home", "/login"):
        if marker in base:
            base = base.split(marker)[0].rstrip("/")
    return base


def _detect_login_state(page) -> str:
    """authenticated | form | sso | unknown (mirrors census_probe semantics)."""
    try:
        if "login" not in (page.url or "").lower():
            has_shell = page.locator("header").count() > 0 or page.locator(
                "main, body nav, button:has-text('New')"
            ).count() > 0
            has_form = page.locator(
                "input[type='password']"
            ).count() > 0
            if has_shell and not has_form:
                return "authenticated"
            if has_form:
                return "form"
    except Exception:  # noqa: BLE001
        pass
    try:
        if page.locator("input[type='password']").count() > 0:
            return "form"
        sso = page.locator(
            "button:has-text('SSO'), a:has-text('Sign in'), "
            "button:has-text('Sign in')"
        )
        if sso.count() > 0:
            return "sso"
    except Exception:  # noqa: BLE001
        pass
    return "unknown"


def _snapshot_list_state(page, token: str) -> Dict[str, Any]:
    """DOM snapshot of the list page: row/card count + token visibility scoped
    to row/card containers vs ``main`` inner_text (a toast must not count as
    the row — the caller settles past toast dismissal before scanning)."""
    card_count = 0
    card_method = "none"
    for selector in _ROW_SELECTOR_CANDIDATES:
        try:
            count = page.locator(selector).count()
        except Exception:  # noqa: BLE001
            count = 0
        if count:
            card_count, card_method = count, selector
            break
    token_in_cards = False
    for selector in _ROW_SELECTOR_CANDIDATES:
        try:
            if page.locator(f"{selector}:has-text('{token}')").count() > 0:
                token_in_cards = True
                break
        except Exception:  # noqa: BLE001
            continue
    try:
        main_text = page.locator("main").inner_text(timeout=3000)
    except Exception:  # noqa: BLE001
        try:
            main_text = page.locator("body").inner_text(timeout=3000)
        except Exception:  # noqa: BLE001
            main_text = ""
    return {
        "card_count": card_count,
        "card_count_method": card_method,
        "token_in_cards": token_in_cards,
        "token_in_main_text": bool(token) and token in (main_text or ""),
    }


def _open_create_modal(page, result: Dict[str, Any]) -> Optional[Any]:
    """Click a create button and return the modal container (or None)."""
    create_btn = None
    for label in _CREATE_BUTTON_CANDIDATES:
        try:
            loc = page.locator(f"button:has-text('{label}'):visible")
        except Exception:  # noqa: BLE001
            loc = page.locator("button")  # never matches below
        if loc.count() > 0:
            create_btn = loc.first
            result["evidence"]["create_button_label"] = label
            break
    if create_btn is None:
        return None
    create_btn.click(timeout=5000)

    # Source-true modal first, then any visible overlay/dialog.
    try:
        page.wait_for_selector("text=New Reference Project", timeout=4000)
        result["evidence"]["modal_title"] = "New Reference Project"
    except Exception:  # noqa: BLE001
        try:
            page.wait_for_selector(
                "div.fixed.inset-0:visible, [role='dialog']:visible",
                timeout=4000,
            )
            result["evidence"]["modal_title"] = "(overlay discovered generically)"
        except Exception:  # noqa: BLE001
            return None
    return page.locator("div.fixed.inset-0, [role='dialog']").last


def run_probe(project: str, keep_token: bool = False) -> Dict[str, Any]:
    """Drive the create flow and return the evidence dict (verdict included)."""
    from playwright.sync_api import sync_playwright

    token = f"PROBE-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    result: Dict[str, Any] = {
        "probe": "ref_row_destiny",
        "project": project,
        "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
        "token": token,
        "verdict": "",
        "status": "error",
        "evidence": {},
        "notes": [],
    }
    base_url = _base_url(project)
    result["base_url"] = base_url
    storage_state = _auth_storage_state(project)
    result["storage_state"] = str(storage_state) if storage_state else ""

    post_captures: List[Dict[str, Any]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx_kwargs: Dict[str, Any] = {}
        if storage_state:
            ctx_kwargs["storage_state"] = str(storage_state)
        context = browser.new_context(**ctx_kwargs)
        page = context.new_page()

        # ── (0) connectivity check (30s) + auth gate ────────────────────
        try:
            page.goto(
                base_url, wait_until="domcontentloaded",
                timeout=CONNECTIVITY_TIMEOUT_SEC * 1000,
            )
        except Exception as exc:  # noqa: BLE001
            result["status"] = "app_not_reachable"
            result["notes"].append(f"goto failed within {CONNECTIVITY_TIMEOUT_SEC}s: {exc}")
            browser.close()
            return result
        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:  # noqa: BLE001
            pass

        state = _detect_login_state(page)
        if state != "authenticated":
            # One SSO round-trip attempt (IdP may remember the session).
            try:
                sso_btn = page.locator(
                    "button:has-text('SSO'), a:has-text('Sign in'), "
                    "button:has-text('Sign in')"
                ).first
                if sso_btn.count() > 0:
                    sso_btn.click(timeout=5000)
                    deadline = time.time() + 25
                    while time.time() < deadline:
                        if _detect_login_state(page) == "authenticated":
                            state = "authenticated"
                            break
                        page.wait_for_timeout(500)
            except Exception:  # noqa: BLE001
                pass
        if state != "authenticated":
            result["status"] = "auth_not_established"
            result["notes"].append(
                "storage-state/SSO session did not yield an authenticated app "
                "shell — refresh the saved session (StorageState.py) and retry"
            )
            browser.close()
            return result

        # ── Route listener: capture Reference create/list POSTs ─────────
        def _on_response(resp) -> None:
            try:
                req = resp.request
                if (
                    req.method == "POST"
                    and "/api/v1/knowledge/references" in (resp.url or "")
                ):
                    post_captures.append(
                        {"url": resp.url, "status": resp.status, "_resp": resp}
                    )
            except Exception:  # noqa: BLE001 — listener must never raise
                pass

        page.on("response", _on_response)

        # ── (1) Reference Library page ──────────────────────────────────
        page.goto(
            f"{base_url}?view=references", wait_until="domcontentloaded",
            timeout=CONNECTIVITY_TIMEOUT_SEC * 1000,
        )
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(1500)

        before = _snapshot_list_state(page, token)
        result["evidence"]["before_create"] = before

        # ── (2) open the create modal + fill unique token name ──────────
        modal = _open_create_modal(page, result)
        if modal is None:
            result["status"] = "target_page_not_found"
            result["notes"].append(
                "no create button / form modal found on ?view=references "
                "(candidates: " + ", ".join(_CREATE_BUTTON_CANDIDATES) + ")"
            )
            result["evidence"]["page_url"] = page.url
            browser.close()
            return result
        try:
            first_input = modal.locator("input:visible").first
            first_input.fill(token, timeout=5000)
            # Second input (client-ish) — harmless if structure differs.
            try:
                modal.locator("input:visible").nth(1).fill(
                    f"{token}-client", timeout=3000
                )
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            result["status"] = "modal_not_found"
            result["notes"].append(
                f"modal opened but its first input could not be filled: {exc}"
            )
            browser.close()
            return result

        # ── (3) submit (label-agnostic) + capture POST response ─────────
        save_btn = None
        try:
            modal_buttons = modal.locator("button:visible")
            for i in range(modal_buttons.count()):
                text = (modal_buttons.nth(i).inner_text() or "").strip()
                if re.search(r"save|create|submit", text, re.IGNORECASE):
                    save_btn = modal_buttons.nth(i)
                    result["evidence"]["save_button_label"] = text
                    break
        except Exception:  # noqa: BLE001
            pass
        if save_btn is None:
            result["status"] = "save_button_not_found"
            result["notes"].append(
                "no Save/Create/Submit button found inside the modal"
            )
            browser.close()
            return result
        save_btn.click(timeout=5000)

        deadline = time.time() + POST_WAIT_SEC
        while time.time() < deadline and not post_captures:
            page.wait_for_timeout(200)

        post_evidence: Dict[str, Any] = {"captured": bool(post_captures)}
        if post_captures:
            capture = post_captures[0]
            resp = capture.pop("_resp")
            body_text = ""
            try:
                body_text = resp.text()
            except Exception as exc:  # noqa: BLE001
                post_evidence["body_read_error"] = str(exc)
            capture["body"] = body_text[:2000]
            capture["token_in_body"] = token in (body_text or "")
            try:
                payload = json.loads(body_text or "{}")
                capture["body_project_name"] = str(
                    payload.get("project_name") or ""
                )
            except Exception:  # noqa: BLE001
                pass
            post_evidence.update(capture)
        result["evidence"]["create_post"] = post_evidence

        # Wait for the SPA to refresh the list, then settle PAST toast
        # dismissal (the toast must not be counted as the created row).
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(POST_SETTLE_MS)

        # ── (4) DOM snapshot right after create ─────────────────────────
        after_create = _snapshot_list_state(page, token)
        result["evidence"]["after_create"] = after_create

        # ── (5) persistence oracle: authenticated API GET ───────────────
        try:
            api = page.evaluate(
                """async () => {
                    const r = await fetch('/api/v1/knowledge/references');
                    const text = await r.text();
                    return {status: r.status, body: text};
                }"""
            )
            result["evidence"]["persistence_check"] = {
                "method": "api_get_/api/v1/knowledge/references",
                "db_check_available": False,
                "db_check_reason": (
                    "no DB helper exists for the DealForce app's own "
                    "datastore (the harness DB does not hold app rows)"
                ),
                "status": api.get("status"),
                "token_in_list": token in str(api.get("body") or ""),
                "body_bytes": len(str(api.get("body") or "")),
            }
        except Exception as exc:  # noqa: BLE001
            result["evidence"]["persistence_check"] = {
                "method": "api_get_/api/v1/knowledge/references",
                "error": str(exc)[:300],
            }

        # ── (6) explicit reload + re-scan ───────────────────────────────
        page.reload(wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(RELOAD_SETTLE_MS)
        after_reload = _snapshot_list_state(page, token)
        result["evidence"]["after_reload"] = after_reload

        # ── (7) three-way verdict (evidence-backed) ─────────────────────
        post_ok = bool(post_evidence.get("captured")) and 200 <= int(
            post_evidence.get("status") or 0
        ) < 300
        token_in_post = bool(post_evidence.get("token_in_body"))
        visible_before = after_create["token_in_cards"]
        visible_after = after_reload["token_in_cards"]

        if not post_ok or not token_in_post:
            result["verdict"] = "creation_not_persisted"
        elif visible_before and not visible_after:
            result["verdict"] = "list_state_reset"
        elif not visible_after:
            result["verdict"] = "creation_not_reflected_after_refresh"
        elif visible_before and visible_after:
            result["verdict"] = "probe_could_not_reproduce"
        else:  # pragma: no cover — defensive
            result["verdict"] = "creation_not_reflected_after_refresh"

        result["verdict_basis"] = {
            "post_ok": post_ok,
            "token_in_post_body": token_in_post,
            "token_in_cards_before_reload": visible_before,
            "token_in_cards_after_reload": visible_after,
            "token_in_api_list": bool(
                (result["evidence"].get("persistence_check") or {})
                .get("token_in_list")
            ),
        }
        result["status"] = "ok"
        if not keep_token:
            result["notes"].append(
                "probe created one Reference record "
                f"({token}) — delete it manually if the flow keeps it"
            )
        browser.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reference row-destiny probe — create a Reference record "
                    "with a unique token and qualify why the row is not found "
                    "afterwards (three-way verdict with evidence).",
    )
    parser.add_argument("--project", default="dealforce",
                        help="Project name (default: dealforce)")
    parser.add_argument("--keep-token", action="store_true",
                        help="Suppress the created-record reminder note")
    parser.add_argument("--output", default="",
                        help="Override output JSON path")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    try:
        result = run_probe(args.project, keep_token=args.keep_token)
    except Exception as exc:  # noqa: BLE001 — probe must always emit JSON
        result = {
            "probe": "ref_row_destiny",
            "project": args.project,
            "probe_time": datetime.now(timezone.utc).astimezone().isoformat(),
            "status": "error",
            "verdict": "",
            "error": str(exc)[:500],
        }

    output = (
        Path(args.output)
        if args.output
        else _repo_root() / "notes" / "dealforce" / "harness"
        / "_ref_row_destiny_probe_result.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
    )

    print(json.dumps({
        "verdict": result.get("verdict", ""),
        "status": result.get("status", ""),
        "token": result.get("token", ""),
        "output": str(output),
    }, ensure_ascii=False, indent=2))
    if result.get("status") == "app_not_reachable":
        print("app not reachable — probe aborted (this is a supported outcome)")
        return 2
    if result.get("status") == "auth_not_established":
        print("auth could not be established — refresh the saved SSO session")
        return 3
    if result.get("status") != "ok":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
