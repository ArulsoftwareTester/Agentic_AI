"""Save an SSO-authenticated browser session for the runtime census probe.

DealForce (and other trust-proxy SSO apps) cannot be logged in headlessly:
the login page has no username/password form, only an SSO redirect button,
and the IdP requires a real interactive sign-in (possibly with MFA). The
server-side "remembered session" lives in cookies inside the operator's
real browser — a fresh headless Playwright context has none.

This tool opens a VISIBLE (headed) browser at the app URL, lets the
operator complete the SSO sign-in manually (exactly once), then persists
the authenticated session (cookies + localStorage) to
``notes/<project>/harness/storage_state.json``. Every subsequent census /
pipeline run reuses that file (census_probe loads it automatically), so no
credential entry is ever needed again — until the session expires, at
which point simply re-run this tool.

Usage:
    python -m semantic_harness._12_runtime_probe.save_sso_session --project dealforce
    python -m semantic_harness._12_runtime_probe.save_sso_session --project dealforce --timeout 300
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe.census_probe import _detect_login_state

logger = logging.getLogger(__name__)

# Poll interval while waiting for the operator to finish the SSO sign-in.
POLL_INTERVAL_SEC = 2.0
DEFAULT_TIMEOUT_SEC = 300  # 5 minutes for a manual login (+ possible MFA)


def _resolve_base_url(config) -> str:
    """Derive the app base URL from the project config (same rules as census)."""
    base_url = (config.dashboard_url or config.login_url or "").rstrip("/")
    if not base_url:
        base_url = "http://localhost:5173"
    if "/home" in base_url:
        base_url = base_url.split("/home")[0].rstrip("/")
    elif "/login" in base_url:
        base_url = base_url.split("/login")[0].rstrip("/")
    # Strip view params (e.g. "…/dealforce-test/?view=dashboard").
    return base_url.split("?")[0].rstrip("/")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Save an SSO-authenticated session (storage_state.json) "
        "for the runtime census probe.",
    )
    parser.add_argument("--project", default="testing_coworker",
                        help="Project name (default: testing_coworker)")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SEC,
                        help="Seconds to wait for the manual sign-in "
                        f"(default: {DEFAULT_TIMEOUT_SEC})")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        from playwright.async_api import async_playwright
    except ImportError:
        logger.error("Playwright is not installed — run: pip install playwright")
        return 2

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()
    base_url = _resolve_base_url(config)
    output_path = config.output_dir / "storage_state.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"[SaveSSO] Opening a VISIBLE browser at: {base_url}")
    print("[SaveSSO] Complete the SSO sign-in manually in that window.")
    print(f"[SaveSSO] The session will be auto-saved once the app shell "
          f"renders (polling up to {args.timeout}s).")
    print(f"[SaveSSO] Target file: {output_path}")

    async def _run() -> bool:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=False)
            context = await browser.new_context()
            page = await context.new_page()
            await page.goto(base_url, wait_until="domcontentloaded", timeout=60000)

            deadline = time.time() + args.timeout
            saved = False
            while time.time() < deadline:
                state = await _detect_login_state(page)
                if state == "authenticated":
                    await context.storage_state(path=str(output_path))
                    logger.info("[SaveSSO] Authenticated state detected — session saved to %s",
                                output_path)
                    print(f"[SaveSSO] Session saved: {output_path}")
                    print("[SaveSSO] Future pipeline runs will reuse this session "
                          "automatically (no credential entry needed).")
                    saved = True
                    break
                logger.info("[SaveSSO] Waiting for sign-in... (current state: %s, at %s)",
                            state, page.url)
                await asyncio.sleep(POLL_INTERVAL_SEC)

            await browser.close()

        return saved

    saved = asyncio.run(_run())

    if not saved:
        print("[SaveSSO] Timed out waiting for the authenticated state — "
              "session NOT saved. Re-run this tool and try again.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
